from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase

from . import views


class ResultApprovalMethodTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="result-approval-method-user", password="test"
        )
        self.factory = RequestFactory()

    def test_bulk_result_approval_rejects_get_requests(self):
        request = self.factory.get("/results/approve-all/")
        request.user = self.user
        response = views.approve_all_results(request)
        self.assertEqual(response.status_code, 405)
