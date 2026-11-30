/* SPDX-License-Identifier: MIT */
#include <limits.h>
#include <stdio.h>
#include <string.h>
#include <zephyr/device.h>
#include <zephyr/drivers/uart.h>
#include <zephyr/kernel.h>
#include <zmk/endpoints.h>
#include <zmk/keymap.h>
#include <zmk/usb.h>
#if IS_ENABLED(CONFIG_ZMK_SPLIT_BLE) && IS_ENABLED(CONFIG_ZMK_SPLIT_ROLE_CENTRAL)
#include <zephyr/bluetooth/conn.h>
#endif
#include <analytics/bigram.h>
#include <analytics/collector.h>
#include <analytics/persistence.h>
#include <analytics/recent.h>

#define ANALYTICS_UART DT_NODELABEL(analytics_cdc_acm_uart)

BUILD_ASSERT(DT_NODE_HAS_STATUS(ANALYTICS_UART, okay), "Include usb-poc.overlay");
#if DT_HAS_CHOSEN(zmk_studio_rpc_uart)
BUILD_ASSERT(!DT_SAME_NODE(ANALYTICS_UART, DT_CHOSEN(zmk_studio_rpc_uart)),
             "Analytics must not share the Studio UART");
#endif

static const struct device *const serial = DEVICE_DT_GET(ANALYTICS_UART);

/* Large snapshots live in BSS, never on the 3 KB USB thread stack. */
static struct analytics_poc_snapshot usb_stats;
static struct analytics_bigram_counts usb_bigrams;
static struct analytics_recent_log usb_recent;

static bool connected(void) {
    uint32_t dtr = 0;
    return uart_line_ctrl_get(serial, UART_LINE_CTRL_DTR, &dtr) == 0 && dtr;
}

/* The CDC driver releases its ring claim when it schedules USB DMA. A second
 * producer write can then overwrite an in-flight transfer. Feed this private
 * port only on TX-ready, one contiguous short USB packet per completion. */
static K_SEM_DEFINE(tx_submitted, 0, 1);
static struct k_spinlock tx_lock;
static const uint8_t *tx_data;
static size_t tx_remaining, tx_ring_offset;
static int tx_written;

static void tx_ready(const struct device *dev, void *unused) {
    k_spinlock_key_t key = k_spin_lock(&tx_lock);
    if (tx_data && uart_irq_update(dev) && uart_irq_tx_ready(dev)) {
        size_t length = MIN(tx_remaining, CONFIG_CDC_ACM_BULK_EP_MPS - 1);
        length = MIN(length, CONFIG_USB_CDC_ACM_RINGBUF_SIZE - tx_ring_offset);
        uart_irq_tx_disable(dev);
        tx_written = uart_fifo_fill(dev, tx_data, length);
        if (tx_written > 0) {
            tx_ring_offset = (tx_ring_offset + tx_written) % CONFIG_USB_CDC_ACM_RINGBUF_SIZE;
        }
        tx_data = NULL;
        k_sem_give(&tx_submitted);
    }
    k_spin_unlock(&tx_lock, key);
}

static bool send_text(const char *text) {
    size_t remaining = strlen(text);
    while (remaining) {
        if (!connected()) {
            return false;
        }
        k_spinlock_key_t key = k_spin_lock(&tx_lock);
        tx_data = (const uint8_t *)text;
        tx_remaining = remaining;
        uart_irq_tx_enable(serial);
        k_spin_unlock(&tx_lock, key);
        if (k_sem_take(&tx_submitted, K_SECONDS(5)) != 0) {
            key = k_spin_lock(&tx_lock);
            uart_irq_tx_disable(serial);
            tx_data = NULL;
            k_sem_reset(&tx_submitted);
            k_spin_unlock(&tx_lock, key);
            return false;
        }
        int written = tx_written;
        if (written <= 0) {
            return false;
        }
        text += written;
        remaining -= written;
    }
    return true;
}

#if IS_ENABLED(CONFIG_ZMK_SPLIT_BLE) && IS_ENABLED(CONFIG_ZMK_SPLIT_ROLE_CENTRAL)
struct disconnect_stats {
    int count;
    int reason;
    int64_t uptime_ms;
};

static struct k_spinlock disconnect_lock;
static struct disconnect_stats split = {.reason = -1, .uptime_ms = -1};
static struct disconnect_stats host = {.reason = -1, .uptime_ms = -1};

static void record_disconnect(struct bt_conn *conn, uint8_t reason) {
    struct bt_conn_info info;
    if (bt_conn_get_info(conn, &info) || info.type != BT_CONN_TYPE_LE) {
        return;
    }
    /* The right half is central to the left half and peripheral to the PC. */
    struct disconnect_stats *link = info.role == BT_CONN_ROLE_CENTRAL ? &split : &host;
    int64_t now = k_uptime_get();
    k_spinlock_key_t key = k_spin_lock(&disconnect_lock);
    if (link->count < INT_MAX) {
        link->count++;
    }
    link->reason = reason;
    link->uptime_ms = now;
    k_spin_unlock(&disconnect_lock, key);
}

BT_CONN_CB_DEFINE(analytics_connections) = {.disconnected = record_disconnect};
#endif

static void send_diagnostics(void) {
    char buffer[384];
    int peak = -1, capacity = -1, drops = -1, reason = -1;
    int host_drops = -1, host_reason = -1;
    int64_t host_time = -1, split_time = -1;
#if IS_ENABLED(CONFIG_USB_NRFX) && IS_ENABLED(CONFIG_MEM_SLAB_TRACE_MAX_UTILIZATION)
    /* Event pool in the pinned Zephyr usb_dc_nrfx.c. Includes the event being handled. */
    extern struct k_mem_slab fifo_elem_slab;
    peak = k_mem_slab_max_used_get(&fifo_elem_slab);
    capacity = CONFIG_USB_NRFX_EVT_QUEUE_SIZE;
#endif
#if IS_ENABLED(CONFIG_ZMK_SPLIT_BLE) && IS_ENABLED(CONFIG_ZMK_SPLIT_ROLE_CENTRAL)
    k_spinlock_key_t key = k_spin_lock(&disconnect_lock);
    drops = split.count;
    reason = split.reason;
    split_time = split.uptime_ms;
    host_drops = host.count;
    host_reason = host.reason;
    host_time = host.uptime_ms;
    k_spin_unlock(&disconnect_lock, key);
#endif
    snprintf(buffer, sizeof(buffer),
             "{\"uptime_ms\":%lld,\"output\":\"%s\",\"layer_mask\":%lu,"
             "\"usb_events_peak\":%d,\"usb_events_capacity\":%d,"
             "\"split_disconnects\":%d,\"last_split_reason\":%d,\"last_split_disconnect_ms\":%lld,"
             "\"host_disconnects\":%d,\"last_host_reason\":%d,"
             "\"last_host_disconnect_ms\":%lld,\"usb_hid_ready\":%s}\n",
             (long long)k_uptime_get(),
             zmk_endpoints_selected().transport == ZMK_TRANSPORT_USB ? "USB" : "BLE",
             (unsigned long)zmk_keymap_layer_state(), peak, capacity, drops, reason, (long long)split_time,
             host_drops, host_reason, (long long)host_time,
             zmk_usb_is_hid_ready() ? "true" : "false");
    send_text(buffer);
}

static bool send_values8(const uint16_t values[ANALYTICS_TIME_BINS]) {
    char buffer[96];
    snprintf(buffer, sizeof(buffer), "[%u,%u,%u,%u,%u,%u,%u,%u]",
             (unsigned int)values[0], (unsigned int)values[1], (unsigned int)values[2],
             (unsigned int)values[3], (unsigned int)values[4], (unsigned int)values[5],
             (unsigned int)values[6], (unsigned int)values[7]);
    return send_text(buffer);
}

static bool send_values6(const uint16_t values[ANALYTICS_PAIR_BINS]) {
    char buffer[72];
    snprintf(buffer, sizeof(buffer), "[%u,%u,%u,%u,%u,%u]",
             (unsigned int)values[0], (unsigned int)values[1], (unsigned int)values[2],
             (unsigned int)values[3], (unsigned int)values[4], (unsigned int)values[5]);
    return send_text(buffer);
}

static bool send_position_histogram(const uint16_t values[][ANALYTICS_TIME_BINS]) {
    if (!send_text("[")) {
        return false;
    }
    for (unsigned int p = 0; p < ANALYTICS_POSITION_COUNT; ++p) {
        if (p && !send_text(",")) {
            return false;
        }
        if (!send_values8(values[p])) {
            return false;
        }
    }
    return send_text("]");
}

static void send_snapshot(void) {
    struct analytics_storage_status storage;
    char buffer[384];
    zmk_analytics_capture(&usb_stats, &usb_bigrams, &storage);
    if (!send_text("{\"protocol\":\"zmk-analytics-poc\",\"version\":3,"
                   "\"development_unprotected\":true,\"persistent\":")) {
        return;
    }
    snprintf(buffer, sizeof(buffer), "%s,\"storage\":{\"state\":\"%s\",\"generation\":%lu,"
             "\"error_count_session\":%lu,\"last_error\":%d,\"dirty\":%s,\"recovered\":%s},",
             storage.enabled ? "true" : "false", storage.state,
             (unsigned long)storage.generation,
             (unsigned long)storage.error_count_session, storage.last_error,
             storage.dirty ? "true" : "false", storage.recovered ? "true" : "false");
    if (!send_text(buffer)) {
        return;
    }
#if IS_ENABLED(CONFIG_ZMK_ANALYTICS_PERSISTENCE)
    if (!send_text("\"physical_layout_id\":\"" CONFIG_ZMK_ANALYTICS_LAYOUT_ID "\","
                   "\"layout_tracking\":\"manual\",")) {
        return;
    }
#endif
    if (!send_text("\"measurement\":\"source_events\",\"presses\":[")) {
        return;
    }
    for (unsigned int i = 0; i < ANALYTICS_POSITION_COUNT; ++i) {
        snprintf(buffer, sizeof(buffer), "%s[%lu,%lu]", i ? "," : "",
                 (unsigned long)usb_stats.presses[i][ANALYTICS_LOCAL],
                 (unsigned long)usb_stats.presses[i][ANALYTICS_PERIPHERAL]);
        if (!send_text(buffer)) {
            return;
        }
    }
    snprintf(buffer, sizeof(buffer), "],\"releases\":[%lu,%lu],\"invalid_positions\":%lu,"
             "\"saturated\":%s,\"quality\":{\"duplicate_downs\":%lu,\"orphan_releases\":%lu,"
             "\"timing_discards\":%lu,\"pair_config_errors\":%lu,"
             "\"histogram_saturated\":%s},",
             (unsigned long)usb_stats.releases[ANALYTICS_LOCAL],
             (unsigned long)usb_stats.releases[ANALYTICS_PERIPHERAL],
             (unsigned long)usb_stats.invalid_positions,
             usb_stats.saturated ? "true" : "false",
             (unsigned long)usb_stats.duplicate_downs,
             (unsigned long)usb_stats.orphan_releases,
             (unsigned long)usb_stats.timing_discards,
             (unsigned long)usb_stats.pair_config_errors,
             usb_stats.histogram_saturated ? "true" : "false");
    if (!send_text(buffer)) {
        return;
    }
    if (!send_text("\"timing\":{\"hold_bins_ms\":[20,40,60,80,100,200,500],"
                   "\"interval_bins_ms\":[50,100,150,200,300,500,1000],"
                   "\"pair_bins_ms\":[20,40,60,80,100],\"hold\":")) {
        return;
    }
    if (!send_position_histogram(usb_stats.hold)) {
        return;
    }
    if (!send_text(",\"same_key\":")) {
        return;
    }
    if (!send_position_histogram(usb_stats.same_key)) {
        return;
    }
    if (!send_text(",\"idle_before_press\":")) {
        return;
    }
    if (!send_position_histogram(usb_stats.idle_before_press)) {
        return;
    }
    if (!send_text(",\"pairs\":[")) {
        return;
    }
    for (unsigned int i = 0; i < usb_stats.pair_count; ++i) {
        snprintf(buffer, sizeof(buffer),
                 "%s{\"positions\":[%u,%u],\"near\":[",
                 i ? "," : "", (unsigned int)usb_stats.pairs[i][0],
                 (unsigned int)usb_stats.pairs[i][1]);
        if (!send_text(buffer)) {
            return;
        }
        for (unsigned int c = 0; c < ANALYTICS_TIMING_CLASSES; ++c) {
            if (c && !send_text(",")) {
                return;
            }
            if (!send_values6(usb_stats.pair_near[i][c])) {
                return;
            }
        }
        if (!send_text("],\"overlap\":[")) {
            return;
        }
        for (unsigned int c = 0; c < ANALYTICS_TIMING_CLASSES; ++c) {
            if (c && !send_text(",")) {
                return;
            }
            if (!send_values6(usb_stats.pair_overlap[i][c])) {
                return;
            }
        }
        if (!send_text("]}")) {
            return;
        }
    }
    send_text("]}}\n");
}

static void send_bigrams(void) {
    zmk_analytics_bigrams_copy(&usb_bigrams);
    char buffer[384];
    if (!send_text("{\"protocol\":\"zmk-analytics-poc\",\"version\":3,\"kind\":\"bigrams\","
                   "\"positions\":")) {
        return;
    }
    snprintf(buffer, sizeof(buffer), "%u,\"saturated\":%s,\"counts\":[",
             (unsigned int)ANALYTICS_POSITION_COUNT,
             usb_bigrams.saturated ? "true" : "false");
    if (!send_text(buffer)) {
        return;
    }
    for (unsigned int a = 0; a < ANALYTICS_POSITION_COUNT; ++a) {
        if (a && !send_text(",")) {
            return;
        }
        if (!send_text("[")) {
            return;
        }
        for (unsigned int b = 0; b < ANALYTICS_POSITION_COUNT; ++b) {
            snprintf(buffer, sizeof(buffer), "%s%u", b ? "," : "",
                     (unsigned int)usb_bigrams.counts[a][b]);
            if (!send_text(buffer)) {
                return;
            }
        }
        if (!send_text("]")) {
            return;
        }
    }
    send_text("]}\n");
}

static void send_recent(void) {
    zmk_analytics_recent_copy(&usb_recent);
    char buffer[160];
    snprintf(buffer, sizeof(buffer),
             "{\"protocol\":\"zmk-analytics-poc\",\"version\":3,\"kind\":\"recent\","
             "\"positions\":%u,\"capacity\":%u,\"next_sequence\":%lu,\"count\":%u,"
             "\"events\":[",
             (unsigned int)ANALYTICS_POSITION_COUNT, (unsigned int)ANALYTICS_RECENT_CAPACITY,
             (unsigned long)usb_recent.next_sequence, (unsigned int)usb_recent.count);
    if (!send_text(buffer)) {
        return;
    }
    for (unsigned int i = 0; i < usb_recent.count; ++i) {
        const struct analytics_recent_event *event = analytics_recent_get(&usb_recent, i);
        if (!event) {
            break;
        }
        snprintf(buffer, sizeof(buffer), "%s[%lu,%lu,%u,%u]", i ? "," : "",
                 (unsigned long)event->sequence, (unsigned long)event->timestamp_ms,
                 (unsigned int)event->position, (unsigned int)event->source);
        if (!send_text(buffer)) {
            return;
        }
    }
    /* Keep the existing four-element tuples readable by older host tools. */
    if (!send_text("],\"layers\":[")) {
        return;
    }
    for (unsigned int i = 0; i < usb_recent.count; ++i) {
        const struct analytics_recent_event *event = analytics_recent_get(&usb_recent, i);
        if (!event) {
            return;
        }
        if (event->layer_id == ANALYTICS_LAYER_UNKNOWN) {
            snprintf(buffer, sizeof(buffer), "%snull", i ? "," : "");
        } else {
            snprintf(buffer, sizeof(buffer), "%s%u", i ? "," : "", (unsigned int)event->layer_id);
        }
        if (!send_text(buffer)) {
            return;
        }
    }
    send_text("]}\n");
}

static void diagnostic_thread(void *a, void *b, void *c) {
    ARG_UNUSED(a);
    ARG_UNUSED(b);
    ARG_UNUSED(c);
    if (!device_is_ready(serial) || uart_irq_callback_user_data_set(serial, tx_ready, NULL) < 0) {
        return;
    }
    char command[8];
    size_t used = 0;
    bool overflow = false;
    while (true) {
        unsigned char byte;
        if (!connected()) {
            used = 0;
            overflow = false;
            /* Discard stale commands, not statistics, when the host closes. */
            while (uart_poll_in(serial, &byte) == 0) {
            }
            k_sleep(K_MSEC(100));
            continue;
        }
        if (uart_poll_in(serial, &byte) != 0) {
            k_sleep(K_MSEC(20));
            continue;
        }
        if (byte == '\n') {
            command[used] = '\0';
            if (!overflow && strcmp(command, "DIAG") == 0) {
                send_diagnostics();
            } else if (!overflow && strcmp(command, "GET") == 0) {
                send_snapshot();
            } else if (!overflow && strcmp(command, "SAVE") == 0) {
                int error = zmk_analytics_save();
                char reply[64];
                snprintf(reply, sizeof(reply), "{\"saved\":%s,\"error\":%d}\n",
                         error == 0 ? "true" : "false", error);
                send_text(reply);
            } else if (!overflow && strcmp(command, "BIGRAMS") == 0) {
                send_bigrams();
            } else if (!overflow && strcmp(command, "RECENT") == 0) {
                send_recent();
            } else {
                send_text("{\"error\":\"unknown_command\"}\n");
            }
            used = 0;
            overflow = false;
            /* Bound request rate even if a host continuously sends GET. */
            k_sleep(K_MSEC(100));
        } else if (byte != '\r') {
            if (used < sizeof(command) - 1) {
                command[used++] = (char)byte;
            } else {
                overflow = true;
            }
        }
    }
}

K_THREAD_DEFINE(analytics_usb_thread, 3072, diagnostic_thread, NULL, NULL, NULL, 14, 0, 0);
