import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from schools.models import School, SchoolUser


class Command(BaseCommand):
    help = "Create an isolated AcademiaLink demo school and administrator from environment variables."

    def handle(self, *args, **options):
        staging_bootstrap = os.environ.get(
            "ACADEMIALINK_STAGING_BOOTSTRAP_ADMIN", ""
        ).strip().lower() in {"1", "true", "yes"}
        password = os.environ.get("DJANGO_BOOTSTRAP_ADMIN_PASSWORD")
        if not password and staging_bootstrap:
            password = os.environ.get("ACADEMIALINK_TEST_ADMIN_PASSWORD")
        if not password:
            self.stdout.write("Bootstrap skipped: no staging/demo admin password configured.")
            return

        User = get_user_model()
        username = os.environ.get(
            "DJANGO_BOOTSTRAP_ADMIN_USERNAME",
            "academialink-staging-admin" if staging_bootstrap else "academialink-admin",
        )
        email = os.environ.get(
            "DJANGO_BOOTSTRAP_ADMIN_EMAIL",
            os.environ.get("ACADEMIALINK_TEST_ADMIN_EMAIL", "admin@academialink.demo"),
        )
        school_name = os.environ.get("DJANGO_BOOTSTRAP_SCHOOL_NAME", "BC Labs Demo School")
        subdomain = os.environ.get("DJANGO_BOOTSTRAP_SCHOOL_SUBDOMAIN", "academialink-demo")

        # This installation opens the newest school record, so adding a demo
        # school next to a real one would hide the real school from everyone.
        if School.objects.exists() and not School.objects.filter(subdomain=subdomain).exists():
            raise CommandError(
                "Refusing to create a demo school because this installation already has a school."
            )

        school, _ = School.objects.get_or_create(
            subdomain=subdomain,
            defaults={
                "name": school_name,
                "email": email,
                "status": "active",
                "is_demo": True,
            },
        )
        if not school.is_demo:
            raise CommandError(
                "Refusing to bootstrap an administrator into a school not marked as a demo school."
            )

        user = User.objects.filter(username=username).first()
        if user is None:
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password,
                is_staff=True,
                is_superuser=True,
            )
            self.stdout.write(self.style.SUCCESS("Created staging administrator."))
        else:
            self.stdout.write("Staging administrator already exists; password was not changed.")

        membership, _ = SchoolUser.objects.get_or_create(
            user=user,
            school=school,
            defaults={"role": "admin", "is_active": True},
        )
        if membership.role != "admin" or not membership.is_active:
            membership.role = "admin"
            membership.is_active = True
            membership.save(update_fields=["role", "is_active"])
        self.stdout.write(self.style.SUCCESS("AcademiaLink demo workspace is ready."))
