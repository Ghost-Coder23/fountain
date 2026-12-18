"""Optional Google OR-Tools CP-SAT backend for whole-school timetables.

The backend receives already-built lesson domains from the domain service.
It only solves assignments; persistence and the independent publish validator
remain outside the solver.
"""
from collections import defaultdict


def solve_cpsat(*, tasks, candidate_domains, fixed_teacher_day_load=None,
                max_variables=150000, max_seconds=20, random_seed=17):
    """Return one candidate per task, or None when CP-SAT cannot be used.

    A returned dict with assignments=None means CP-SAT proved the model
    infeasible or did not find a solution within the configured time limit.
    The caller may then use its bounded CSP fallback.
    """
    try:
        from ortools.sat.python import cp_model
    except ImportError:
        return None

    if len(tasks) != len(candidate_domains):
        raise ValueError("Each lesson task must have exactly one candidate domain.")
    if any(not domain for domain in candidate_domains):
        return {"assignments": None, "status": "empty_domain"}

    model = cp_model.CpModel()
    variables = []
    by_class_slot = defaultdict(list)
    by_teacher_slot = defaultdict(list)
    by_room_slot = defaultdict(list)
    by_teacher_day = defaultdict(list)
    by_class_day = defaultdict(list)
    by_class_subject_day = defaultdict(list)
    objective = []

    variable_count = sum(len(domain) for domain in candidate_domains)
    if variable_count > max_variables:
        return None

    for task_index, (task, domain) in enumerate(zip(tasks, candidate_domains)):
        task_vars = []
        for candidate_index, candidate in enumerate(domain):
            score, day, period, teacher, room = candidate
            var = model.NewBoolVar(f"x_{task_index}_{candidate_index}")
            task_vars.append(var)
            slot = (day, period.pk)
            by_class_slot[(task["class"].pk, *slot)].append(var)
            by_teacher_slot[(teacher.pk, *slot)].append(var)
            by_room_slot[(room.pk, *slot)].append(var)
            by_teacher_day[(teacher.pk, day)].append(var)
            by_class_day[(task['class'].pk, day)].append(var)
            by_class_subject_day[(task['class'].pk, task['subject'].pk, day)].append(var)
            objective.append((int(score * 1000), var))
        model.AddExactlyOne(task_vars)
        variables.append((task_vars, domain))

    for group in (by_class_slot, by_teacher_slot, by_room_slot):
        for group_vars in group.values():
            if len(group_vars) > 1:
                model.AddAtMostOne(group_vars)

    fixed_teacher_day_load = fixed_teacher_day_load or {}
    teachers = {}
    for task in tasks:
        for teacher in task["teachers"]:
            teachers[teacher.pk] = teacher
    for (teacher_id, day), group_vars in by_teacher_day.items():
        teacher = teachers[teacher_id]
        remaining = max(0, teacher.max_periods_per_day - fixed_teacher_day_load.get((teacher_id, day), 0))
        model.Add(sum(group_vars) <= remaining)

    # Soft objective 1: distribute each class's weekly lessons across the
    # five teaching days instead of concentrating them on a few days.
    class_task_counts = defaultdict(int)
    subject_weekly_counts = {}
    for task in tasks:
        class_task_counts[task["class"].pk] += 1
        subject_weekly_counts[(task["class"].pk, task["subject"].pk)] = task["subject"].periods_per_week
    balance_terms = []
    for class_id, weekly_count in class_task_counts.items():
        for day in range(1, 6):
            count_vars = by_class_day.get((class_id, day), [])
            count = model.NewIntVar(0, weekly_count, f"class_{class_id}_day_{day}_count")
            model.Add(count == sum(count_vars))
            deviation = model.NewIntVar(0, 5 * weekly_count, f"class_{class_id}_day_{day}_deviation")
            model.AddAbsEquality(deviation, 5 * count - weekly_count)
            balance_terms.append(100 * deviation)

    # Soft objective 2: avoid scheduling repeated occurrences of the same
    # subject for a class on the same day when the weekly load allows it.
    repeat_terms = []
    for (class_id, subject_id), weekly_count in subject_weekly_counts.items():
        preferred_daily = 1 if weekly_count <= 5 else (weekly_count + 4) // 5
        for day in range(1, 6):
            count_vars = by_class_subject_day.get((class_id, subject_id, day), [])
            if not count_vars:
                continue
            excess = model.NewIntVar(0, weekly_count, f"repeat_{class_id}_{subject_id}_{day}")
            model.Add(sum(count_vars) <= preferred_daily + excess)
            repeat_terms.append(250 * excess)

    # Candidate scores provide deterministic tie-breaking. Hard constraints
    # are represented separately and cannot be traded away by the objective.
    model.Minimize(
        sum(cost * var for cost, var in objective)
        + sum(balance_terms)
        + sum(repeat_terms)
    )

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max_seconds
    solver.parameters.num_search_workers = 8
    solver.parameters.random_seed = random_seed
    status = solver.Solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {"assignments": None, "status": solver.StatusName(status)}

    chosen = []
    for task_vars, domain in variables:
        selected = next((i for i, var in enumerate(task_vars) if solver.BooleanValue(var)), None)
        if selected is None:
            return {"assignments": None, "status": "incomplete_solution"}
        chosen.append(domain[selected])
    return {
        "assignments": chosen,
        "status": solver.StatusName(status),
        "objective": solver.ObjectiveValue(),
        "wall_time": solver.WallTime(),
    }
