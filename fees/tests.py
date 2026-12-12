from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase

from . import views


class FeePaymentMethodTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="fee-payment-method-user", password="test"
        )
        self.factory = RequestFactory()

    def test_record_payment_rejects_get_requests(self):
        request = self.factory.get("/fees/invoices/1/payment/")
        request.user = self.user
        response = views.record_payment(request, invoice_pk=1)
        self.assertEqual(response.status_code, 405)


    def test_fee_structure_delete_rejects_get_requests(self):
        request = self.factory.get("/fees/structures/1/delete/")
        request.user = self.user
        response = views.fee_structure_delete(request, pk=1)
        self.assertEqual(response.status_code, 405)
