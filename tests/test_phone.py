import unittest

import phone


class PhoneRoutesTest(unittest.TestCase):
    def test_phone_can_price_place_edit_frauds_and_get_ikb_slips(self):
        self.assertEqual(phone.POST_ROUTES, {"/api/preview", "/api/prepare", "/api/place", "/api/cancel", "/api/frauds",
                                             "/api/push-token", "/api/ikb/build", "/api/ikb/choose", "/api/ikb/stake",
                                             "/api/ikb/remove"})

    def test_phone_cannot_cash_out_or_move_money(self):
        for path in ("/api/cashout", "/api/cashout-quote", "/api/move-funds"):
            self.assertNotIn(path, phone.POST_ROUTES)
