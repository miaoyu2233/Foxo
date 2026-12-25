"""Regression tests for PR #3 Items 2-4 reliability improvements (without menu prediction)."""

from contextlib import ExitStack
import time
import unittest
from unittest.mock import Mock, patch

import numpy as np

from foxo import config as cfg, translate_cache, worker


def rect(x, y, w=120, h=28):
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


class TestPR3Reliability(unittest.TestCase):
    def setUp(self):
        worker.reset_dedup_state()
        self.addCleanup(worker.reset_dedup_state)
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.dict(
            cfg.config,
            enable_cache=False,
            ocr_engine='rapidocr',
            capture_engine='mss',
            enable_incremental_ocr=True,
            temporal_confirm_frames=1,
            active_game_pack='none',
            use_directml=False,
        ))
        stack.enter_context(patch.object(worker, '_HAS_DXGI', False))
        stack.enter_context(patch.object(worker, 'lookup_glossary_exact', side_effect={
            '画面設定': '画面设置',
            '残り12回': '剩余12次',
            '残り13回': '剩余13次',
            'ゲームに戻る': '返回游戏',
        }.__getitem__))
        self.events = []
        self.a = np.zeros((385, 641, 3), np.uint8)
        self.a[30:46, 48:112] = 230
        self.a[280:295, 419:477] = 240
        self.rows = [(rect(25, 22), '画面設定', 0.99), (rect(390, 272), '残り12回', 0.99)]

    def scan(self, frame, rows=(), *, force=False, pos=(17, 32), hwnd=1, provider='baidu'):
        self.events.clear()
        errors = []
        pruned = []
        w = worker.TranslationWorker(
            'ja', 'zh-CN', mode='window', target_hwnd=hwnd,
            provider=provider, force_refresh=force,
        )
        w.result_ready.connect(lambda b, t, s: self.events.append((t, b)))
        w.prune_stale.connect(pruned.append)
        w.finished_error.connect(errors.append)

        def recognize(image, *args, **kwargs):
            self.events.append(('ocr', image.shape))
            return rows, 1

        with patch.object(worker, 'is_window_foreground', return_value=True), \
             patch.object(worker, 'is_window_valid', return_value=True), \
             patch.object(worker, 'get_window_rect', return_value=(*pos, 641, 385)), \
             patch.object(w, '_safe_capture_region', return_value=frame), \
             patch.object(worker, '_run_ocr_on_image', side_effect=recognize):
            w.run()
        return [t for t, _ in self.events], errors, pruned

    def test_no_menu_prediction_or_galgame_mode_present(self):
        self.assertNotIn('menu_prediction', cfg.DEFAULT_CONFIG)
        self.assertNotIn('galgame_mode', cfg.DEFAULT_CONFIG)
        self.assertFalse(hasattr(translate_cache, 'menu_read'))
        self.assertFalse(hasattr(translate_cache, 'menu_write'))
        self.assertFalse(hasattr(worker._state, 'menu_memory'))

    def test_item2_background_animation_outside_boxes_does_not_cancel_translation(self):
        bg = self.a.copy()
        bg[100:250] = 255  # Strictly outside text box y=22..50

        def slow(*_args):
            time.sleep(0.26)
            return '画面设置'

        with patch.object(worker, 'lookup_glossary_exact', return_value=None), \
             patch.object(worker, 'translate_one', side_effect=slow) as net, \
             patch.object(worker.TranslationWorker, '_grab_check_frame', return_value=('ok', bg)), \
             patch.object(worker, 'frame_hash_distance', return_value=50):
            events, errors, _ = self.scan(self.a, self.rows[:1])
            self.assertEqual(errors, [])
            self.assertEqual(events, ['ocr', '画面设置'])
            self.assertEqual(net.call_count, 1)

    def test_item3_single_char_ui_edit_and_displacement_are_not_reused_as_jitter(self):
        with patch.object(worker, 'lookup_glossary_exact', side_effect={
            '機能を有効にする': '启用功能',
            '機能を無効にする': '禁用功能',
        }.__getitem__):
            events1, errors1, _ = self.scan(self.a, [(rect(25, 22), '機能を有効にする', 0.99)])
            self.assertEqual(errors1, [])
            self.assertEqual(events1, ['ocr', '启用功能'])

            page = self.a.copy()
            page[35:40, 76:80] = 0
            self.assertTrue(worker.anchored_text_pixels_changed(page))
            self.assertFalse(worker.anchored_text_pixels_changed(self.a))
            events2, errors2, _ = self.scan(page, [(rect(25, 22), '機能を無効にする', 0.99)])
            self.assertEqual(errors2, [])
            self.assertEqual(events2, ['ocr', '禁用功能'])

    def test_item3_counter_digit_change_prunes_old_box_and_rescans(self):
        events1, errors1, _ = self.scan(self.a, self.rows)
        self.assertEqual(errors1, [])
        self.assertEqual(events1, ['ocr', '画面设置', '剩余12次'])

        changed = self.a.copy()
        changed[287, 449] = 0  # Single pixel change inside counter box
        self.assertTrue(worker.anchored_text_pixels_changed(changed))
        # Outside all anchor boxes should NOT trigger anchored_text_pixels_changed
        bg_only = self.a.copy()
        bg_only[170:174, 240:246] = 255
        self.assertFalse(worker.anchored_text_pixels_changed(bg_only))

        with patch.object(worker, 'lookup_glossary_exact', side_effect=lambda t: (
            '画面设置' if t == '画面設定' else None
        )), patch.object(worker, 'translate_one', return_value='剩余13次'):
            events2, errors2, pruned = self.scan(
                changed, [(rect(25, 22), '画面設定', 0.99), (rect(390, 272), '残り13回', 0.99)]
            )
            self.assertEqual(errors2, [])
            self.assertIn('剩余13次', events2)
            self.assertNotIn('剩余12次', events2)
            # Counter digit changed (12 -> 13), so old counter box must not be kept in prune_stale
            self.assertEqual(pruned, [[]])

    def test_item3_reconcile_overlay_labels_repairs_missing_labels(self):
        self.scan(self.a, self.rows)
        overlay = Mock(labels=[], _stale_labels={})
        self.assertTrue(worker.reconcile_overlay_labels(overlay))
        events, errors, _ = self.scan(self.a, self.rows)
        self.assertEqual(errors, [])
        self.assertEqual(events, ['ocr', '画面设置', '剩余12次'])

        for text in ['剩余12次', '画面设置']:
            label = Mock()
            label.text.return_value = text
            label.isVisible.return_value = True
            overlay.labels.append(label)
        self.assertFalse(worker.reconcile_overlay_labels(overlay))

    def test_item4_partial_failure_preserves_success_and_retries_only_failed(self):
        with patch.object(worker, 'lookup_glossary_exact', side_effect=lambda t: (
            '画面设置' if t == '画面設定' else None
        )), patch.object(worker, 'translate_one', side_effect=[None, None, '剩余12次']) as net:
            events1, errors1, _ = self.scan(self.a, self.rows)
            self.assertEqual(errors1, [])
            self.assertEqual(events1, ['ocr', '画面设置'])
            self.assertEqual(net.call_count, 1)
            self.assertIsNotNone(worker._state.retry_at)

            # Static page before backoff deadline: no redundant OCR or network call
            events_idle, _, _ = self.scan(self.a, self.rows)
            self.assertEqual(events_idle, [])
            self.assertEqual(net.call_count, 1)

            for expected_calls in (2, 3):
                due = worker._state.retry_at + 0.1
                with patch.object(worker.time, 'monotonic', return_value=due):
                    self.assertTrue(worker.translation_retry_due())
                    events_r, _, _ = self.scan(self.a, self.rows)
                self.assertEqual(net.call_count, expected_calls)
                self.assertIn('画面设置', events_r)

            self.assertIn('剩余12次', events_r)
            self.assertFalse(worker._state.retry_failures)
            self.assertIsNone(worker._state.retry_at)

    def test_item4_backoff_bound_max_two_auto_retries_and_f8_unlock(self):
        with patch.object(worker, 'lookup_glossary_exact', return_value=None), \
             patch.object(worker, 'translate_one', return_value=None) as net:
            self.scan(self.a, self.rows[:1])
            self.assertEqual(net.call_count, 1)

            for _ in range(2):
                due = worker._state.retry_at + 0.1
                with patch.object(worker.time, 'monotonic', return_value=due):
                    self.scan(self.a, self.rows[:1])

            # After initial + 2 auto retries = 3 attempts, static page stops auto-retrying
            self.assertEqual(net.call_count, 3)
            self.assertIsNone(worker._state.retry_at)
            self.assertFalse(worker.translation_retry_due())

            for _ in range(5):
                self.scan(self.a, self.rows[:1])
            self.assertEqual(net.call_count, 3)

            # Manual F8 force refresh unlocks retry immediately
            net.return_value = '画面设置'
            events_force, errors_force, _ = self.scan(self.a, self.rows[:1], force=True)
            self.assertEqual(errors_force, [])
            self.assertIn('画面设置', events_force)
            self.assertEqual(net.call_count, 4)
