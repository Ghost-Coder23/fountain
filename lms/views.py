from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied,ValidationError
from django.shortcuts import get_object_or_404,redirect,render
from django.utils import timezone
from django.db.models import Max,Q
from django.http import Http404,JsonResponse
from django.views.decorators.http import require_POST
from academics.models import Student
from core.services import user_can_access_module
from core.utils import get_default_school
from schools.models import Campus,CampusUserAssignment,SchoolUser
from .forms import CourseForm,LessonForm,AssignmentForm,SubmissionForm
from .models import LearningCourse,Lesson,Assignment,Submission,LessonProgress

def _scope(request):
 school=get_default_school()
 if not school or not user_can_access_module(user=request.user,school=school,module_key="lms"):
  raise PermissionDenied("LMS is not active for this school or your role cannot access it.")
 member=SchoolUser.objects.filter(user=request.user,school=school,is_active=True).first()
 if member is None and not request.user.is_superuser: raise PermissionDenied("You are not a member of this school.")
 campuses=Campus.objects.filter(school=school,is_active=True)
 if member and member.role == "student":
  # Students are scoped through their current enrolment, not staff campus
  # assignments. Without this, ordinary student accounts see an empty LMS.
  student_campus_ids=Student.objects.filter(
   school=school,school_user=member,is_active=True,current_class__isnull=False
  ).values_list("current_class__campus_id",flat=True).distinct()
  campuses=campuses.filter(pk__in=student_campus_ids)
 elif member and member.role not in {"admin","headmaster"} and not request.user.is_superuser:
  ids=CampusUserAssignment.objects.filter(school_user=member,is_active=True).values_list("campus_id",flat=True)
  # A teacher always reaches the campuses of the courses they were given.
  campuses=campuses.filter(Q(pk__in=ids)|Q(pk__in=LearningCourse.objects.filter(school=school,teacher=member).values("campus_id")))
 return school,member,campuses

def _can_manage(member,course):
 return bool(member and (member.role in {"admin","headmaster"} or (member.role=="teacher" and course.teacher_id==member.pk)))

def _managed(request,queryset,course_of,**lookup):
 """Fetch course content that this user may change."""
 school,member,campuses=_scope(request)
 item=get_object_or_404(queryset,**lookup)
 course=course_of(item)
 if course.school_id!=school.pk or not campuses.filter(pk=course.campus_id).exists(): raise Http404
 if not (_can_manage(member,course) or request.user.is_superuser): raise PermissionDenied
 return item

def _edit(request,form,title,success,back_url,back_pk):
 if request.method=="POST" and form.is_valid():
  try: form.save()
  except ValidationError as exc: form.add_error(None," ".join(exc.messages))
  else:
   messages.success(request,success)
   return redirect(back_url,pk=back_pk)
 return render(request,"lms/form.html",{"form":form,"title":title,"back_url":back_url,"back_args":{"pk":back_pk}})

def _next_order(items):
 return (items.aggregate(last=Max("order"))["last"] or 0)+1

@login_required
def dashboard(request):
 school,member,campuses=_scope(request)
 courses=LearningCourse.objects.filter(school=school,campus__in=campuses).select_related("subject","class_section","teacher__user")
 if member and member.role=="teacher": courses=courses.filter(teacher=member)
 elif member and member.role=="student":
  student=Student.objects.filter(school=school,school_user=member,is_active=True).first()
  courses=courses.filter(class_section_id=student.current_class_id,is_published=True) if student and student.current_class_id else courses.none()
 elif member and member.role not in {"admin","headmaster"}: courses=courses.none()
 return render(request,"lms/dashboard.html",{"courses":courses,"can_create":bool(request.user.is_superuser or member and member.role in {"admin","headmaster"})})

@login_required
def course_add(request):
 school,member,campuses=_scope(request)
 if not (request.user.is_superuser or member and member.role in {"admin","headmaster"}): raise PermissionDenied
 form=CourseForm(request.POST or None,school=school,campuses=campuses)
 if request.method=="POST" and form.is_valid():
  course=form.save(commit=False);course.school=school
  try: course.save()
  except ValidationError as exc: form.add_error(None," ".join(exc.messages))
  else:
   messages.success(request,"Course created.")
   return redirect("lms:course_detail",pk=course.pk)
 return render(request,"lms/form.html",{"form":form,"title":"Create course","back_url":"lms:dashboard"})

@login_required
def course_edit(request,pk):
 school,member,campuses=_scope(request)
 if not (request.user.is_superuser or member and member.role in {"admin","headmaster"}): raise PermissionDenied
 course=get_object_or_404(LearningCourse,pk=pk,school=school,campus__in=campuses)
 form=CourseForm(request.POST or None,instance=course,school=school,campuses=campuses)
 return _edit(request,form,"Edit course","Course updated.","lms:course_detail",course.pk)

@login_required
def course_detail(request,pk):
 school,member,campuses=_scope(request)
 course=get_object_or_404(LearningCourse.objects.select_related("class_section","subject","teacher__user"),pk=pk,school=school,campus__in=campuses)
 manager=_can_manage(member,course) or request.user.is_superuser
 if member and member.role=="student":
  student=Student.objects.filter(school=school,school_user=member,is_active=True).first()
  if not student or student.current_class_id!=course.class_section_id or not course.is_published: raise PermissionDenied
 elif member and member.role=="teacher" and not manager: raise PermissionDenied
 lessons=course.lessons.all() if manager else course.lessons.filter(is_published=True).filter(Q(release_at__isnull=True)|Q(release_at__lte=timezone.now()))
 assignments=course.assignments.all() if manager else course.assignments.filter(is_published=True)
 student=Student.objects.filter(school=school,school_user=member,is_active=True).first() if member and member.role=="student" else None
 own_submissions={s.assignment_id:s for s in Submission.objects.filter(student=student,assignment__course=course)} if student else {}
 assignments=list(assignments.prefetch_related("submissions__student__user"))
 completed_lesson_ids=set()
 lesson_progress={}
 if student:
  progress_records=LessonProgress.objects.filter(student=student,lesson__in=lessons)
  lesson_progress={record.lesson_id: record for record in progress_records}
  completed_lesson_ids={lesson_id for lesson_id,record in lesson_progress.items() if record.is_completed}
 progress_by_lesson={}
 if manager:
  learner_records=LessonProgress.objects.filter(lesson__in=lessons).select_related("student__user")
  for record in learner_records:
   record.progress_percent=round(
    min(100,(record.watched_seconds/record.duration_seconds)*100)
   ) if record.duration_seconds else 0
   progress_by_lesson.setdefault(record.lesson_id,[]).append(record)
 for lesson in lessons:
  lesson.playback_progress=lesson_progress.get(lesson.pk)
  lesson.learner_progress=progress_by_lesson.get(lesson.pk,[])
 lesson_total=lessons.count()
 lesson_completion_percent=round((len(completed_lesson_ids)/lesson_total)*100) if student and lesson_total else 0
 for assignment in assignments: assignment.my_submission=own_submissions.get(assignment.pk)
 now=timezone.now()
 for assignment in assignments:
  assignment.accepts_work=now<=assignment.due_at or assignment.allow_late_submissions
 quizzes=course.quizzes.all() if manager else course.quizzes.filter(is_published=True)
 return render(request,"lms/course_detail.html",{"course":course,"lessons":lessons,"assignments":assignments,"quizzes":quizzes,"manager":manager,"can_edit_course":bool(request.user.is_superuser or member and member.role in {"admin","headmaster"}),"student":student,"completed_lesson_ids":completed_lesson_ids,"lesson_progress":lesson_progress,"lesson_total":lesson_total,"lesson_completion_percent":lesson_completion_percent})

@login_required
def lesson_add(request,pk):
 school,member,campuses=_scope(request)
 course=get_object_or_404(LearningCourse,pk=pk,school=school,campus__in=campuses)
 if not (_can_manage(member,course) or request.user.is_superuser): raise PermissionDenied
 lesson=Lesson(course=course,created_by=request.user,order=_next_order(course.lessons))
 form=LessonForm(request.POST or None,request.FILES or None,instance=lesson)
 return _edit(request,form,"Add lesson","Lesson saved.","lms:course_detail",course.pk)

@login_required
def lesson_edit(request,pk):
 lesson=_managed(request,Lesson.objects.select_related("course"),lambda item:item.course,pk=pk)
 form=LessonForm(request.POST or None,request.FILES or None,instance=lesson)
 return _edit(request,form,"Edit lesson","Lesson updated.","lms:course_detail",lesson.course_id)

@login_required
def assignment_add(request,pk):
 school,member,campuses=_scope(request)
 course=get_object_or_404(LearningCourse,pk=pk,school=school,campus__in=campuses)
 if not (_can_manage(member,course) or request.user.is_superuser): raise PermissionDenied
 form=AssignmentForm(request.POST or None,instance=Assignment(course=course,created_by=request.user))
 return _edit(request,form,"Create assignment","Assignment saved.","lms:course_detail",course.pk)

@login_required
def assignment_edit(request,pk):
 assignment=_managed(request,Assignment.objects.select_related("course"),lambda item:item.course,pk=pk)
 form=AssignmentForm(request.POST or None,instance=assignment)
 return _edit(request,form,"Edit assignment","Assignment updated.","lms:course_detail",assignment.course_id)

@login_required
def assignment_submit(request,pk):
 school,member,campuses=_scope(request)
 if not member or member.role!="student": raise PermissionDenied
 student=Student.objects.filter(school=school,school_user=member,is_active=True).first()
 assignment=get_object_or_404(Assignment.objects.select_related("course"),pk=pk,course__school=school,course__campus__in=campuses,is_published=True)
 if not student or student.current_class_id!=assignment.course.class_section_id: raise PermissionDenied
 existing=Submission.objects.filter(assignment=assignment,student=student).first()
 closed=None
 if existing and existing.status=="graded": closed="This work has already been graded, so it cannot be replaced."
 elif timezone.now()>assignment.due_at and not assignment.allow_late_submissions: closed="The submission deadline has passed."
 if closed:
  messages.error(request,closed)
  return redirect("lms:course_detail",pk=assignment.course_id)
 form=SubmissionForm(request.POST or None,request.FILES or None,instance=existing)
 if request.method=="POST" and form.is_valid():
  submission=form.save(commit=False);submission.assignment=assignment;submission.student=student;submission.status="submitted";submission.submitted_at=timezone.now();submission.save()
  messages.success(request,"Assignment submitted.")
  return redirect("lms:course_detail",pk=assignment.course_id)
 return render(request,"lms/form.html",{"form":form,"title":f"Submit: {assignment.title}","back_url":"lms:course_detail","back_args":{"pk":assignment.course_id}})

@login_required
@require_POST
def submission_grade(request,pk):
 school,member,campuses=_scope(request)
 submission=get_object_or_404(Submission.objects.select_related("assignment__course"),pk=pk,assignment__course__school=school,assignment__course__campus__in=campuses)
 if not (_can_manage(member,submission.assignment.course) or request.user.is_superuser): raise PermissionDenied
 try:
  from decimal import Decimal,InvalidOperation
  score=Decimal(request.POST.get("score",""))
 except (InvalidOperation,ValueError):
  messages.error(request,"Enter a valid numeric score.")
  return redirect("lms:course_detail",pk=submission.assignment.course_id)
 submission.score=score;submission.feedback=request.POST.get("feedback","").strip();submission.status="graded";submission.graded_at=timezone.now();submission.graded_by=member
 try: submission.save()
 except ValidationError as exc:
  messages.error(request," ".join(exc.messages))
 else: messages.success(request,"Submission graded.")
 return redirect("lms:course_detail",pk=submission.assignment.course_id)

from decimal import Decimal,InvalidOperation
from django.db import transaction
from .forms import QuizForm,QuizQuestionForm
from .models import Quiz,QuizQuestion,QuizChoice,QuizAttempt,QuizAnswer

@login_required
def quiz_add(request,pk):
 school,member,campuses=_scope(request)
 course=get_object_or_404(LearningCourse,pk=pk,school=school,campus__in=campuses)
 if not (_can_manage(member,course) or request.user.is_superuser): raise PermissionDenied
 form=QuizForm(request.POST or None,instance=Quiz(course=course,created_by=request.user))
 if request.method=="POST" and form.is_valid():
  try: quiz=form.save()
  except ValidationError as exc: form.add_error(None," ".join(exc.messages))
  else:
   messages.success(request,"Quiz created. Add questions before publishing it.")
   return redirect("lms:quiz_detail",pk=quiz.pk)
 return render(request,"lms/form.html",{"form":form,"title":"Create quiz","back_url":"lms:course_detail","back_args":{"pk":course.pk}})

@login_required
def quiz_edit(request,pk):
 quiz=_managed(request,Quiz.objects.select_related("course"),lambda item:item.course,pk=pk)
 form=QuizForm(request.POST or None,instance=quiz)
 return _edit(request,form,"Edit quiz","Quiz updated.","lms:quiz_detail",quiz.pk)

@login_required
@require_POST
def quiz_publish(request,pk):
 quiz=_managed(request,Quiz.objects.select_related("course"),lambda item:item.course,pk=pk)
 if not quiz.is_published and not quiz.questions.exists():
  messages.error(request,"Add at least one question before publishing this quiz.")
 else:
  quiz.is_published=not quiz.is_published
  quiz.save()
  messages.success(request,"Quiz published. Students in this class can now take it." if quiz.is_published else "Quiz unpublished. Students can no longer see it.")
 return redirect("lms:quiz_detail",pk=quiz.pk)

def _question_form(request,question,title,success):
 quiz=question.quiz
 locked=None
 if quiz.is_published: locked="Unpublish the quiz before changing its questions."
 elif quiz.attempts.exists(): locked="Students have already taken this quiz, so its questions can no longer change."
 if locked:
  messages.error(request,locked)
  return redirect("lms:quiz_detail",pk=quiz.pk)
 form=QuizQuestionForm(request.POST or None,instance=question)
 if request.method=="POST" and form.is_valid():
  try:
   with transaction.atomic():
    question=form.save()
    question.choices.all().delete()
    if question.question_type==QuizQuestion.MCQ:
     for i,text in enumerate(form.cleaned_data["options"],1):
      QuizChoice.objects.create(question=question,text=text,order=i,is_correct=i==form.cleaned_data["correct_choice"])
  except ValidationError as exc:
   form.add_error(None," ".join(exc.messages))
  else:
   messages.success(request,success)
   return redirect("lms:quiz_detail",pk=quiz.pk)
 return render(request,"lms/quiz_question_form.html",{"form":form,"quiz":quiz,"title":title})

@login_required
def quiz_question_add(request,pk):
 quiz=_managed(request,Quiz.objects.select_related("course"),lambda item:item.course,pk=pk)
 question=QuizQuestion(quiz=quiz,order=_next_order(quiz.questions))
 return _question_form(request,question,"Add question","Question added.")

@login_required
def quiz_question_edit(request,pk):
 question=_managed(request,QuizQuestion.objects.select_related("quiz__course"),lambda item:item.quiz.course,pk=pk)
 return _question_form(request,question,"Edit question","Question updated.")

@login_required
def quiz_detail(request,pk):
 school,member,campuses=_scope(request)
 quiz=get_object_or_404(Quiz.objects.select_related("course").prefetch_related("questions__choices"),pk=pk,course__school=school,course__campus__in=campuses)
 manager=_can_manage(member,quiz.course) or request.user.is_superuser
 student=Student.objects.filter(school=school,school_user=member,is_active=True).first() if member and member.role=="student" else None
 if not manager and (not student or student.current_class_id!=quiz.course.class_section_id or not quiz.is_published): raise PermissionDenied
 attempts=QuizAttempt.objects.filter(quiz=quiz,student=student) if student else QuizAttempt.objects.filter(quiz=quiz)
 now=timezone.now()
 for attempt in attempts.filter(status="in_progress"):
  # Close attempts that were left open when their time ran out.
  deadline=quiz.attempt_deadline(attempt)
  if deadline and now>=deadline: _expire_quiz_attempt(attempt)
 attempts=list(attempts.select_related("student__user").prefetch_related("answers__question"))
 start_label,start_blocked="Start attempt",None
 if any(attempt.status=="in_progress" for attempt in attempts): start_label="Resume attempt"
 elif not quiz.questions.exists(): start_blocked="This quiz has no questions yet."
 elif quiz.available_from and now<quiz.available_from: start_blocked=f"Opens {timezone.localtime(quiz.available_from):%d %b %Y %H:%M}"
 elif quiz.due_at and now>quiz.due_at: start_blocked="The deadline has passed."
 elif len(attempts)>=quiz.max_attempts: start_blocked="You have used all your attempts."
 return render(request,"lms/quiz_detail.html",{
  "quiz":quiz,"manager":manager,"student":student,"attempts":attempts,
  "start_label":start_label,"start_blocked":start_blocked,
  # The questions stay hidden until a student has sat the quiz, otherwise
  # they could be prepared before the timer starts.
  "show_questions":manager or any(attempt.status!="in_progress" for attempt in attempts),
 })

def _expire_quiz_attempt(attempt):
 now=timezone.now()
 questions=list(attempt.quiz.questions.all())
 has_written=any(q.question_type==QuizQuestion.WRITTEN for q in questions)
 with transaction.atomic():
  for question in questions:
   if attempt.answers.filter(question=question).exists():
    continue
   if question.question_type==QuizQuestion.MCQ:
    QuizAnswer.objects.create(
     attempt=attempt,question=question,awarded_points=Decimal("0")
    )
   else:
    QuizAnswer.objects.create(
     attempt=attempt,question=question,response_text=""
    )
  attempt.status="submitted" if has_written else "graded"
  attempt.submitted_at=now
  if not has_written:
   attempt.written_score=Decimal("0")
  attempt.save()
 return attempt


@login_required
@require_POST
def quiz_begin(request,pk):
 school,member,campuses=_scope(request)
 if not member or member.role!="student": raise PermissionDenied
 student=Student.objects.filter(school=school,school_user=member,is_active=True).first()
 quiz=get_object_or_404(
  Quiz.objects.select_related("course"),pk=pk,
  course__school=school,course__campus__in=campuses,is_published=True,
 )
 now=timezone.now()
 if not student or student.current_class_id!=quiz.course.class_section_id: raise PermissionDenied
 if quiz.available_from and now<quiz.available_from: raise PermissionDenied("This quiz is not available yet.")
 if quiz.due_at and now>quiz.due_at: raise PermissionDenied("The quiz deadline has passed.")
 if not quiz.questions.exists():
  messages.error(request,"This quiz has no questions yet.")
  return redirect("lms:quiz_detail",pk=quiz.pk)
 active_attempt=QuizAttempt.objects.filter(
  quiz=quiz,student=student,status="in_progress"
 ).order_by("-started_at").first()
 if active_attempt:
  return redirect(f"{redirect('lms:quiz_start',pk=quiz.pk).url}?attempt_id={active_attempt.pk}")
 if QuizAttempt.objects.filter(quiz=quiz,student=student).count()>=quiz.max_attempts:
  raise PermissionDenied("You have used all available attempts.")
 attempt=QuizAttempt.objects.create(quiz=quiz,student=student)
 messages.success(request,"Your quiz attempt has started. The timer is now running.")
 return redirect(f"{redirect('lms:quiz_start',pk=quiz.pk).url}?attempt_id={attempt.pk}")


@login_required
def quiz_start(request,pk):
 school,member,campuses=_scope(request)
 if not member or member.role!="student": raise PermissionDenied
 student=Student.objects.filter(school=school,school_user=member,is_active=True).first()
 quiz=get_object_or_404(
  Quiz.objects.select_related("course").prefetch_related("questions__choices"),
  pk=pk,course__school=school,course__campus__in=campuses,is_published=True,
 )
 if not student or student.current_class_id!=quiz.course.class_section_id: raise PermissionDenied
 attempt_id=request.GET.get("attempt_id") or request.POST.get("attempt_id")
 if not attempt_id:
  return redirect("lms:quiz_detail",pk=quiz.pk)
 attempt=get_object_or_404(
  QuizAttempt,pk=attempt_id,quiz=quiz,student=student
 )
 if attempt.status!="in_progress":
  return redirect("lms:quiz_detail",pk=quiz.pk)
 now=timezone.now()
 deadline=quiz.attempt_deadline(attempt)
 if deadline and now>=deadline:
  _expire_quiz_attempt(attempt)
  messages.warning(request,"Your quiz time has expired. Your attempt has been submitted.")
  return redirect("lms:quiz_detail",pk=quiz.pk)
 if request.method=="POST":
  with transaction.atomic():
   score=Decimal("0")
   has_written=False
   for question in quiz.questions.all():
    selected_id=request.POST.get(f"question_{question.pk}")
    if question.question_type==QuizQuestion.MCQ:
     choice=question.choices.filter(pk=selected_id).first() if selected_id else None
     answer=QuizAnswer(
      attempt=attempt,question=question,selected_choice=choice,
      awarded_points=question.points if choice and choice.is_correct else Decimal("0"),
     )
     if choice and choice.is_correct:
      score+=question.points
     answer.save()
    else:
     has_written=True
     QuizAnswer.objects.create(
      attempt=attempt,question=question,
      response_text=request.POST.get(f"written_{question.pk}","").strip(),
     )
   attempt.mcq_score=score
   attempt.submitted_at=now
   if has_written:
    attempt.status="submitted"
   else:
    attempt.status="graded"
    attempt.written_score=Decimal("0")
   attempt.save()
  messages.success(request,"Quiz submitted. Multiple-choice answers were marked automatically.")
  return redirect("lms:quiz_detail",pk=quiz.pk)
 remaining_seconds=(
  max(0,int((deadline-now).total_seconds())) if deadline else None
 )
 return render(request,"lms/quiz_take.html",{
  "quiz":quiz,"questions":quiz.questions.all(),"attempt":attempt,
  "remaining_seconds":remaining_seconds,
 })



@login_required
@require_POST
def quiz_submit(request,pk):
 return redirect("lms:quiz_detail",pk=pk)

@login_required
@require_POST
def quiz_answer_grade(request,pk):
 school,member,campuses=_scope(request)
 answer=get_object_or_404(QuizAnswer.objects.select_related("attempt__quiz__course","question"),pk=pk,attempt__quiz__course__school=school,attempt__quiz__course__campus__in=campuses,question__question_type=QuizQuestion.WRITTEN)
 if not (_can_manage(member,answer.attempt.quiz.course) or request.user.is_superuser): raise PermissionDenied
 try: score=Decimal(request.POST.get("score",""))
 except (InvalidOperation,ValueError):
  messages.error(request,"Enter a valid score.")
  return redirect("lms:quiz_detail",pk=answer.attempt.quiz_id)
 answer.awarded_points=score;answer.feedback=request.POST.get("feedback","").strip();answer.graded_by=member;answer.graded_at=timezone.now()
 try:
  answer.save()
  attempt=answer.attempt
  pending=attempt.answers.filter(question__question_type=QuizQuestion.WRITTEN,awarded_points__isnull=True).exists()
  if not pending:
   attempt.written_score=sum((a.awarded_points or 0 for a in attempt.answers.filter(question__question_type=QuizQuestion.WRITTEN)),start=Decimal("0"))
   attempt.status="graded";attempt.save()
 except ValidationError as exc: messages.error(request," ".join(exc.messages))
 else: messages.success(request,"Written response graded.")
 return redirect("lms:quiz_detail",pk=answer.attempt.quiz_id)


@login_required
@require_POST
def lesson_progress_update(request,pk):
 school,member,campuses=_scope(request)
 if not member or member.role!="student": raise PermissionDenied
 student=Student.objects.filter(school=school,school_user=member,is_active=True).first()
 lesson=get_object_or_404(
  Lesson.objects.select_related("course"),
  pk=pk,course__school=school,course__campus__in=campuses,is_published=True,
 )
 if not student or student.current_class_id!=lesson.course.class_section_id or not lesson.is_available:
  raise PermissionDenied
 if not lesson.video_file:
  return JsonResponse({"error":"Playback tracking is available for uploaded videos."},status=400)
 try:
  watched=int(request.POST.get("watched_seconds","0"))
  duration=int(request.POST.get("duration_seconds","0"))
 except (TypeError,ValueError):
  return JsonResponse({"error":"Invalid playback position."},status=400)
 if watched<0 or duration<0 or duration>86400 or watched>duration:
  return JsonResponse({"error":"Playback position or duration is invalid."},status=400)
 progress,created=LessonProgress.objects.get_or_create(
  lesson=lesson,student=student,
  defaults={"watched_seconds":watched,"duration_seconds":duration},
 )
 if not progress.is_completed:
  progress.watched_seconds=watched
  progress.duration_seconds=duration
  progress.save(update_fields=["watched_seconds","duration_seconds","updated_at"])
 return JsonResponse({
  "saved":True,"watched_seconds":progress.watched_seconds,
  "duration_seconds":progress.duration_seconds,"completed":progress.is_completed,
 })


@login_required
@require_POST
def lesson_complete(request,pk):
 school,member,campuses=_scope(request)
 if not member or member.role!="student": raise PermissionDenied
 student=Student.objects.filter(school=school,school_user=member,is_active=True).first()
 lesson=get_object_or_404(
  Lesson.objects.select_related("course"),
  pk=pk,course__school=school,course__campus__in=campuses,
  is_published=True,
 )
 if not student or student.current_class_id!=lesson.course.class_section_id or not lesson.is_available:
  raise PermissionDenied
 progress,created=LessonProgress.objects.get_or_create(
  lesson=lesson,student=student,
  defaults={"is_completed":True,"completed_at":timezone.now()},
 )
 if not progress.is_completed:
  progress.is_completed=True
  progress.completed_at=timezone.now()
  progress.save(update_fields=["is_completed","completed_at","updated_at"])
 messages.success(request,"Lesson marked as complete.")
 return redirect("lms:course_detail",pk=lesson.course_id)
