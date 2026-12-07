import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from schools.models import School, SchoolUser


class Command(BaseCommand):
    help = "Create an isolated AcademiaLink demo school and administrator from environment variables."

    def handle(self, *args, **options):
        password = os.environ.get("DJANGO_BOOTSTRAP_ADMIN_PASSWORD")
        if not password:
            self.stdout.write("Bootstrap skipped: no admin password configured.")
            return

        User = get_user_model()
        username = os.environ.get("DJANGO_BOOTSTRAP_ADMIN_USERNAME", "academialink-admin")
        email = os.environ.get("DJANGO_BOOTSTRAP_ADMIN_EMAIL", "admin@academialink.demo")
        school_name = os.environ.get("DJANGO_BOOTSTRAP_SCHOOL_NAME", "BC Labs Demo School")
        subdomain = os.environ.get("DJANGO_BOOTSTRAP_SCHOOL_SUBDOMAIN", "academialink-demo")

        school, _ = School.objects.get_or_create(
            subdomain=subdomain,
            defaults={
                "name": school_name,
                "email": email,
                "status": "active",
                "is_demo": True,
            },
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

        SchoolUser.objects.get_or_create(
            user=user,
            school=school,
            defaults={"role": "admin", "is_active": True},
        )
        self.stdout.write(self.style.SUCCESS("AcademiaLink demo workspace is ready."))
