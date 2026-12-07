from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from schools.models import School
from .models import ModuleDefinition, ModuleDependency, SchoolModule
from .services import activate_module, deactivate_module, install_module


class ModuleLifecycleTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="module-admin", password="test-password"
        )
        self.school = School.objects.create(
            name="Test School", subdomain="module-test",
            email="school@example.test", status="active",
        )
        self.students = ModuleDefinition.objects.create(
            key="test-students", name="Students", app_label="students",
            is_core=False, category="academic",
        )
        self.library = ModuleDefinition.objects.create(
            key="library", name="Library", app_label="library",
            category="operations",
        )
        ModuleDependency.objects.create(module=self.library, dependency=self.students)

    def test_module_can_be_installed_and_activated(self):
        install_module(school=self.school, module_key="test-students", actor=self.user)
        record = activate_module(
            school=self.school, module_key="test-students", actor=self.user
        )
        self.assertTrue(record.is_installed)
        self.assertTrue(record.is_enabled)

    def test_paid_module_requires_entitlement(self):
        paid = ModuleDefinition.objects.create(
            key="accounting-pro", name="Accounting Pro",
            app_label="accounting_pro", is_paid=True, requires_subscription=True,
            category="finance",
        )
        with self.assertRaises(ValidationError):
            install_module(school=self.school, module_key=paid.key)

    def test_dependency_must_be_enabled_before_activation(self):
        install_module(school=self.school, module_key="library", actor=self.user)
        with self.assertRaises(ValidationError):
            activate_module(school=self.school, module_key="library")

    def test_deactivation_preserves_installation_and_blocks_dependents(self):
        install_module(school=self.school, module_key="test-students")
        activate_module(school=self.school, module_key="test-students")
        install_module(school=self.school, module_key="library")
        activate_module(school=self.school, module_key="library")
        with self.assertRaises(ValidationError):
            deactivate_module(school=self.school, module_key="test-students")

        deactivate_module(school=self.school, module_key="library")
        students = deactivate_module(school=self.school, module_key="test-students")
        self.assertTrue(students.is_installed)
        self.assertFalse(students.is_enabled)
        self.assertEqual(SchoolModule.objects.count(), 2)


    def test_core_modules_cannot_be_deactivated(self):
        core_module = ModuleDefinition.objects.create(
            key="test-core", name="Core", app_label="core",
            is_core=True, category="platform",
        )
        install_module(school=self.school, module_key=core_module.key)
        activate_module(school=self.school, module_key=core_module.key)
        with self.assertRaises(ValidationError):
            deactivate_module(school=self.school, module_key=core_module.key)
