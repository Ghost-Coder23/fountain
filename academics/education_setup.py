"""Non-destructive academic defaults for a school's selected education types."""

from academics.models import ClassLevel


LEVEL_TEMPLATES = {
    "primary": [
        ("ECD A", "early_years"),
        ("ECD B", "early_years"),
        ("Grade 1", "primary"),
        ("Grade 2", "primary"),
        ("Grade 3", "primary"),
        ("Grade 4", "primary"),
        ("Grade 5", "primary"),
        ("Grade 6", "primary"),
        ("Grade 7", "primary"),
    ],
    "secondary": [
        ("Form 1", "secondary"),
        ("Form 2", "secondary"),
        ("Form 3", "secondary"),
        ("Form 4", "secondary"),
        ("Lower Sixth", "secondary"),
        ("Upper Sixth", "secondary"),
    ],
}


def configure_school_education(school, education_types):
    """Seed a stage's standard class levels only when that stage has none.

    Existing class levels are never renamed, reordered, or deleted. Schools remain
    free to customise their academic structure after the initial setup.
    """
    created = []
    for education_type in education_types:
        if education_type not in LEVEL_TEMPLATES:
            continue

        template = LEVEL_TEMPLATES[education_type]
        stage_values = {stage for _name, stage in template}
        if ClassLevel.objects.filter(
            school=school, education_stage__in=stage_values
        ).exists():
            continue

        for order, (name, stage) in enumerate(template, start=1):
            level = ClassLevel.objects.create(
                school=school,
                name=name,
                education_stage=stage,
                order=order,
            )
            created.append(level)

    return created
