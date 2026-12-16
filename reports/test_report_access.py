"""Report cards, class downloads and who may build which report."""
import io
import zipfile

from django.urls import reverse
from openpyxl import load_workbook

from results.test_results_access import ResultsAccessTestCase
from .models import ReportDefinition


class ReportDownloadTests(ResultsAccessTestCase):
    def setUp(self):
        self.client.force_login(self.admin)

    def test_report_card_survives_markup_in_names_and_comments(self):
        result = self._result(self.student_a, self.term2)
        result.teacher_comment = "Improving <b but 5 < 6 & needs work"
        result.save()
        self.student_a.user.last_name = "O'Neil <x> & Sons"
        self.student_a.user.save()
        response = self.client.get(reverse("reports:generate", args=[self.student_a.pk, self.term2.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(b"".join(response).startswith(b"%PDF") if response.streaming else response.content.startswith(b"%PDF"))

    def test_class_zip_holds_one_card_for_each_student_with_published_marks(self):
        self._result(self.student_a, self.term2)
        self._result(self.student_a2, self.term2, status="submitted")
        response = self.client.get(reverse("reports:generate_class", args=[self.class_a.pk, self.term2.pk]))
        content = b"".join(response) if response.streaming else response.content
        names = zipfile.ZipFile(io.BytesIO(content)).namelist()
        self.assertEqual(len(names), 1)
        self.assertIn("A-1", names[0])

    def test_class_zip_without_published_marks_explains_why(self):
        response = self.client.get(reverse("reports:generate_class", args=[self.class_a.pk, self.term2.pk]), follow=True)
        self.assertContains(response, "no approved results")


class ReportBuilderAccessTests(ResultsAccessTestCase):
    def test_saved_report_the_user_may_not_open_does_not_lock_them_out(self):
        ReportDefinition.objects.create(
            school=self.school, name="Staff", report_type="hr_employees", columns=[], created_by=self.admin,
        )
        self.client.force_login(self.teacher)
        response = self.client.get(reverse("reports:builder"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'value="hr_employees"')

    def test_students_are_sent_to_their_own_results_and_parents_refused(self):
        self.client.force_login(self.student_a_user)
        self.assertRedirects(
            self.client.get(reverse("reports:dashboard")),
            reverse("results:student_results", args=[self.student_a.pk]),
        )
        self.client.force_login(self.parent)
        self.assertEqual(self.client.get(reverse("reports:builder")).status_code, 403)

    def test_overview_only_links_to_apps_the_role_can_read(self):
        url = reverse("reports:dashboard")
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(url).context["open_modules"], [])
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_excel_export_handles_slashes_and_formulas(self):
        self.student_a.user.first_name = "=1+1"
        self.student_a.user.save()
        report = ReportDefinition.objects.create(
            school=self.school, name="Form 1/2 [list]", report_type="students", columns=[], created_by=self.admin,
        )
        self.client.force_login(self.admin)
        response = self.client.get(reverse("reports:builder_excel", args=[report.pk]))
        self.assertEqual(response.status_code, 200)
        sheet = load_workbook(io.BytesIO(response.content)).active
        self.assertFalse([cell for row in sheet.iter_rows() for cell in row if cell.data_type == "f"])
