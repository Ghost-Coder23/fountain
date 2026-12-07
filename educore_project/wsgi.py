"""
WSGI config for educore_project project.
"""
import logging
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'educore_project.settings')

application = get_wsgi_application()


def _bootstrap_staging_test_admin():
    """Create a disposable full-access staging admin only when explicitly enabled."""
    if os.environ.get('ACADEMIALINK_STAGING_BOOTSTRAP_ADMIN') != '1':
        return

    email = os.environ.get('ACADEMIALINK_TEST_ADMIN_EMAIL')
    password = os.environ.get('ACADEMIALINK_TEST_ADMIN_PASSWORD')
    if not email or not password:
        logging.getLogger(__name__).error(
            'Staging admin bootstrap is enabled but credentials are missing.'
        )
        return

    from django.contrib.auth import get_user_model
    from django.db import transaction
    from schools.models import School, SchoolUser

    User = get_user_model()
    username = 'admin'

    with transaction.atomic():
        user = User.objects.filter(username=username).first()
        if user is None:
            user = User.objects.filter(email__iexact=email).first()
        if user is None:
            user = User(username=username, email=email)

        user.email = email
        user.is_active = True
        user.is_staff = True
        user.is_superuser = True
        user.set_password(password)
        user.save()

        school = School.objects.order_by('id').first()
        if school is None:
            # Render's temporary SQLite filesystem can start empty after a deploy.
            # Provision a disposable staging school so the test administrator has
            # a real school workspace and default Main Campus to enter.
            school = School.objects.create(
                name="AcademiaLink Demo School",
                subdomain="academialink-demo",
                email=email,
                status="active",
                is_demo=True,
                subscription_active=True,
            )
        if school is not None:
            SchoolUser.objects.update_or_create(
                user=user,
                school=school,
                defaults={'role': 'admin', 'is_active': True},
            )

    logging.getLogger(__name__).warning(
        'AcademiaLink staging full-access administrator is ready: %s', email
    )


_bootstrap_staging_test_admin()
