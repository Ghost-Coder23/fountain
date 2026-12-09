from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied,ValidationError
from django.shortcuts import get_object_or_404,redirect,render
from django.utils import timezone
from django.db.models import Q
from django.views.decorators.http import require_POST
from academics.models import Student
from core.services import user_can_access_module
from core.utils import get_default_school
from schools.models import Campus,CampusUserAssignment,SchoolUser
from .forms import CourseForm,LessonForm,AssignmentForm,SubmissionForm
from .models import LearningCourse,Lesson,Assignment,Submission

def _scope(request):
 school=get_default_school()
 if not school or not user_can_access_module(user=request.user,school=school,module_key="lms"):
  raise PermissionDenied("LMS is not active for this school or your role cannot access it.")
 member=SchoolUser.objects.filter(user=request.user,school=school,is_active=True).first()
 if member is None and not request.user.is_superuser: raise PermissionDenied("You are not a member of this school.")
 campuses=Campus.objects.filter(school=school,is_active=True)
 if member and member.role not in {"admin","headmaster"} and not request.user.is_superuser:
  ids=CampusUserAssignment.objects.filter(school_user=member,is_active=True).values_list("campus_id",flat=True)
  campuses=campuses.filter(pk__in=ids)
 return school,member,campuses

def _can_manage(member,course):
 return bool(member and (member.role in {"admin","headmaster"} or (member.role=="teacher" and course.teacher_id==member.pk)))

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
  except ValidationError as exc: form.add_error(None,exc)
  else:
   messages.success(request,"Course created.")
   return redirect("lms:course_detail",pk=course.pk)
 return render(request,"lms/form.html",{"form":form,"title":"Create course","back_url":"lms:dashboard"})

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
 for assignment in assignments: assignment.my_submission=own_submissions.get(assignment.pk)
 return render(request,"lms/course_detail.html",{"course":course,"lessons":lessons,"assignments":assignments,"manager":manager,"student":student})

@login_required
def lesson_add(request,pk):
 school,member,campuses=_scope(request)
 course=get_object_or_404(LearningCourse,pk=pk,school=school,campus__in=campuses)
 if not (_can_manage(member,course) or request.user.is_superuser): raise PermissionDenied
 form=LessonForm(request.POST or None,request.FILES or None)
 if request.method=="POST" and form.is_valid():
  lesson=form.save(commit=False);lesson.course=course;lesson.created_by=request.user;lesson.save()
  messages.success(request,"Lesson saved.")
  return redirect("lms:course_detail",pk=course.pk)
 return render(request,"lms/form.html",{"form":form,"title":"Add lesson","back_url":"lms:course_detail","back_args":{"pk":course.pk}})

@login_required
def assignment_add(request,pk):
 school,member,campuses=_scope(request)
 course=get_object_or_404(LearningCourse,pk=pk,school=school,campus__in=campuses)
 if not (_can_manage(member,course) or request.user.is_superuser): raise PermissionDenied
 form=AssignmentForm(request.POST or None)
 if request.method=="POST" and form.is_valid():
  assignment=form.save(commit=False);assignment.course=course;assignment.created_by=request.user;assignment.save()
  messages.success(request,"Assignment saved.")
  return redirect("lms:course_detail",pk=course.pk)
 return render(request,"lms/form.html",{"form":form,"title":"Create assignment","back_url":"lms:course_detail","back_args":{"pk":course.pk}})

@login_required
def assignment_submit(request,pk):
 school,member,campuses=_scope(request)
 if not member or member.role!="student": raise PermissionDenied
 student=Student.objects.filter(school=school,school_user=member,is_active=True).first()
 assignment=get_object_or_404(Assignment.objects.select_related("course"),pk=pk,course__school=school,course__campus__in=campuses,is_published=True)
 if not student or student.current_class_id!=assignment.course.class_section_id: raise PermissionDenied
 existing=Submission.objects.filter(assignment=assignment,student=student).first()
 if existing and existing.status=="graded": raise PermissionDenied("A graded submission cannot be replaced.")
 if timezone.now()>assignment.due_at and not assignment.allow_late_submissions: raise PermissionDenied("The submission deadline has passed.")
 form=SubmissionForm(request.POST or None,request.FILES or None,instance=existing)
 if request.method=="POST" and form.is_valid():
  submission=form.save(commit=False);submission.assignment=assignment;submission.student=student;submission.status="submitted";submission.save()
  messages.success(request,"Assignment submitted.")
  return redirect("lms:course_detail",pk=assignment.course_id)
 return render(request,"lms/form.html",{"form":form,"title":"Submit assignment","back_url":"lms:course_detail","back_args":{"pk":assignment.course_id}})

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
