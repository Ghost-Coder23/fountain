from datetime import date
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from academics.models import AcademicYear,ClassLevel,ClassSection,Student,Subject
from schools.models import School,SchoolUser
from .models import LearningCourse,Lesson,Assignment,Submission,LessonProgress

class LMSIntegrityTests(TestCase):
 def setUp(self):
  self.school=School.objects.create(name="Learning School",subdomain="learning-school",email="learn@example.com")
  self.campus=self.school.campuses.get(code="MAIN")
  self.year=AcademicYear.objects.create(school=self.school,campus=self.campus,name="2026",start_date=date(2026,1,1),end_date=date(2026,12,31),education_stage="primary")
  self.level=ClassLevel.objects.create(school=self.school,name="Grade 5",education_stage="primary",order=5)
  self.section=ClassSection.objects.create(school=self.school,class_level=self.level,section_name="A",academic_year=self.year,campus=self.campus)
  self.subject=Subject.objects.create(school=self.school,name="Mathematics")
  self.teacher_user=get_user_model().objects.create_user(username="lms-teacher")
  self.teacher=SchoolUser.objects.create(user=self.teacher_user,school=self.school,role="teacher")
  self.student_user=get_user_model().objects.create_user(username="lms-student")
  self.student_member=SchoolUser.objects.create(user=self.student_user,school=self.school,role="student")
  self.student=Student.objects.create(user=self.student_user,school=self.school,school_user=self.student_member,admission_number="LMS-001",gender="F",address="",current_class=self.section)
  self.course=LearningCourse.objects.create(school=self.school,campus=self.campus,class_section=self.section,subject=self.subject,teacher=self.teacher,title="Mathematics",code="MATH-G5")
  self.assignment=Assignment.objects.create(course=self.course,title="Fractions",instructions="Solve the questions.",due_at="2026-12-20T12:00:00Z",max_score=Decimal("20"))
 def test_course_cannot_mix_school_and_campus(self):
  other=School.objects.create(name="Other Learning",subdomain="other-learning",email="other@example.com")
  with self.assertRaises(ValidationError):
   LearningCourse(school=self.school,campus=other.campuses.get(code="MAIN"),class_section=self.section,subject=self.subject,teacher=self.teacher,title="Bad",code="BAD").save()
 def test_lesson_order_is_unique_per_course(self):
  Lesson.objects.create(course=self.course,title="Lesson 1",order=1)
  with self.assertRaises(ValidationError):
   Lesson.objects.create(course=self.course,title="Duplicate",order=1)
 def test_student_submission_is_unique_per_assignment(self):
  Submission.objects.create(assignment=self.assignment,student=self.student,response_text="Answer")
  with self.assertRaises(ValidationError):
   Submission.objects.create(assignment=self.assignment,student=self.student,response_text="Second answer")
 def test_score_cannot_exceed_assignment_maximum(self):
  with self.assertRaises(ValidationError):
   Submission.objects.create(assignment=self.assignment,student=self.student,score=Decimal("21"))

from .models import Quiz,QuizQuestion,QuizChoice,QuizAttempt,QuizAnswer

class LMSQuizIntegrityTests(LMSIntegrityTests):
 def setUp(self):
  super().setUp()
  self.quiz=Quiz.objects.create(course=self.course,title="Fractions quiz",max_attempts=2)
  self.mcq=QuizQuestion.objects.create(quiz=self.quiz,prompt="What is 1/2 + 1/2?",question_type=QuizQuestion.MCQ,points=Decimal("2"),order=1)
  self.correct=QuizChoice.objects.create(question=self.mcq,text="1",is_correct=True,order=1)
  self.wrong=QuizChoice.objects.create(question=self.mcq,text="2",is_correct=False,order=2)
 def test_attempt_must_belong_to_course_class(self):
  other=School.objects.create(name="Other quiz school",subdomain="other-quiz-school",email="quizother@example.com")
  other_student_user=get_user_model().objects.create_user(username="other-quiz-student")
  other_member=SchoolUser.objects.create(user=other_student_user,school=other,role="student")
  other_student=Student.objects.create(user=other_student_user,school=other,school_user=other_member,admission_number="OTHER-Q1",gender="M",address="")
  with self.assertRaises(ValidationError):
   QuizAttempt.objects.create(quiz=self.quiz,student=other_student)
 def test_answer_cannot_use_choice_from_another_question(self):
  second=QuizQuestion.objects.create(quiz=self.quiz,prompt="Another?",order=2)
  with self.assertRaises(ValidationError):
   QuizAnswer.objects.create(attempt=QuizAttempt.objects.create(quiz=self.quiz,student=self.student),question=second,selected_choice=self.correct)
 def test_mcq_answer_award_cannot_exceed_question_points(self):
  attempt=QuizAttempt.objects.create(quiz=self.quiz,student=self.student)
  with self.assertRaises(ValidationError):
   QuizAnswer.objects.create(attempt=attempt,question=self.mcq,selected_choice=self.correct,awarded_points=Decimal("3"))
 def test_quiz_rejects_deadline_before_availability(self):
  with self.assertRaises(ValidationError):
   Quiz.objects.create(course=self.course,title="Invalid dates",available_from="2026-12-20T12:00:00Z",due_at="2026-12-19T12:00:00Z")


class LMSStudentCampusScopeTests(LMSIntegrityTests):
 def test_student_uses_current_class_campus_without_staff_assignment(self):
  from types import SimpleNamespace
  from unittest.mock import patch
  from .views import _scope
  # The student has no CampusUserAssignment; their active class is the
  # authoritative source of campus scope for learning content.
  request=SimpleNamespace(user=self.student_user)
  with patch("lms.views.get_default_school",return_value=self.school), patch(
   "lms.views.user_can_access_module",return_value=True
  ):
   school,member,campuses=_scope(request)
  self.assertEqual(school,self.school)
  self.assertEqual(member,self.student_member)
  self.assertEqual(list(campuses.values_list("pk",flat=True)),[self.campus.pk])


from datetime import timedelta
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.backends.db import SessionStore
from django.test import RequestFactory
from django.utils import timezone
from unittest.mock import patch


class LMSQuizWorkflowTests(LMSQuizIntegrityTests):
 def setUp(self):
  super().setUp()
  self.quiz.is_published=True
  self.quiz.time_limit_minutes=2
  self.quiz.save()
  self.factory=RequestFactory()

 def _request(self,method,data=None):
  request=getattr(self.factory,method)(f"/lms/quizzes/{self.quiz.pk}/start/",data or {})
  request.user=self.student_user
  request.session=SessionStore()
  request._messages=FallbackStorage(request)
  return request

 def _scope_patches(self):
  return (
   patch("lms.views.get_default_school",return_value=self.school),
   patch("lms.views.user_can_access_module",return_value=True),
  )

 def test_begin_attempt_records_start_time_and_redirects_to_attempt(self):
  from . import views
  request=self._request("post")
  with self._scope_patches()[0], self._scope_patches()[1]:
   response=views.quiz_begin(request,self.quiz.pk)
  attempt=QuizAttempt.objects.get(quiz=self.quiz,student=self.student)
  self.assertEqual(attempt.status,"in_progress")
  self.assertIsNotNone(attempt.started_at)
  self.assertIn(f"attempt_id={attempt.pk}",response.url)

 def test_quiz_submission_automatically_marks_mcq_and_completes_attempt(self):
  from . import views
  attempt=QuizAttempt.objects.create(quiz=self.quiz,student=self.student)
  request=self._request("post",{
   "attempt_id":str(attempt.pk),
   f"question_{self.mcq.pk}":str(self.correct.pk),
  })
  with self._scope_patches()[0], self._scope_patches()[1]:
   response=views.quiz_start(request,self.quiz.pk)
  attempt.refresh_from_db()
  answer=QuizAnswer.objects.get(attempt=attempt,question=self.mcq)
  self.assertEqual(response.status_code,302)
  self.assertEqual(attempt.status,"graded")
  self.assertEqual(attempt.mcq_score,Decimal("2"))
  self.assertEqual(attempt.score,Decimal("2"))
  self.assertEqual(answer.awarded_points,Decimal("2"))

 def test_expired_attempt_is_closed_and_late_answers_are_not_accepted(self):
  from . import views
  attempt=QuizAttempt.objects.create(
   quiz=self.quiz,student=self.student,
   started_at=timezone.now()-timedelta(minutes=5),
  )
  request=self._request("post",{
   "attempt_id":str(attempt.pk),
   f"question_{self.mcq.pk}":str(self.correct.pk),
  })
  with self._scope_patches()[0], self._scope_patches()[1]:
   response=views.quiz_start(request,self.quiz.pk)
  attempt.refresh_from_db()
  answer=QuizAnswer.objects.get(attempt=attempt,question=self.mcq)
  self.assertEqual(response.status_code,302)
  self.assertEqual(attempt.status,"graded")
  self.assertEqual(attempt.mcq_score,Decimal("0"))
  self.assertEqual(answer.awarded_points,Decimal("0"))

 def test_written_questions_keep_attempt_pending_until_teacher_marks_them(self):
  from . import views
  written=QuizQuestion.objects.create(
   quiz=self.quiz,prompt="Explain your method.",question_type=QuizQuestion.WRITTEN,
   points=Decimal("3"),order=2,
  )
  attempt=QuizAttempt.objects.create(quiz=self.quiz,student=self.student)
  request=self._request("post",{
   "attempt_id":str(attempt.pk),
   f"question_{self.mcq.pk}":str(self.correct.pk),
   f"written_{written.pk}":"I used equivalent fractions.",
  })
  with self._scope_patches()[0], self._scope_patches()[1]:
   response=views.quiz_start(request,self.quiz.pk)
  attempt.refresh_from_db()
  self.assertEqual(response.status_code,302)
  self.assertEqual(attempt.status,"submitted")
  self.assertEqual(attempt.mcq_score,Decimal("2"))
  self.assertIsNone(attempt.score)

 def test_begin_attempt_does_not_exceed_configured_attempt_limit(self):
  from django.core.exceptions import PermissionDenied
  from . import views
  self.quiz.max_attempts=1
  self.quiz.save()
  previous=QuizAttempt.objects.create(quiz=self.quiz,student=self.student)
  previous.status="graded"
  previous.submitted_at=timezone.now()
  previous.written_score=Decimal("0")
  previous.save()
  request=self._request("post")
  with self._scope_patches()[0], self._scope_patches()[1]:
   with self.assertRaises(PermissionDenied):
    views.quiz_begin(request,self.quiz.pk)


 def test_attempt_page_shows_server_calculated_remaining_time(self):
  from . import views
  attempt=QuizAttempt.objects.create(quiz=self.quiz,student=self.student)
  request=self._request("get",{"attempt_id":str(attempt.pk)})
  with self._scope_patches()[0], self._scope_patches()[1]:
   response=views.quiz_start(request,self.quiz.pk)
  self.assertEqual(response.status_code,200)
  self.assertIn(b"Time remaining",response.content)
  self.assertIn(b"quiz-countdown",response.content)

 def test_begin_resumes_existing_attempt_without_consuming_another(self):
  from . import views
  existing=QuizAttempt.objects.create(quiz=self.quiz,student=self.student)
  request=self._request("post")
  with self._scope_patches()[0], self._scope_patches()[1]:
   response=views.quiz_begin(request,self.quiz.pk)
  self.assertEqual(QuizAttempt.objects.filter(quiz=self.quiz,student=self.student).count(),1)
  self.assertIn(f"attempt_id={existing.pk}",response.url)


 def test_quiz_deadline_also_expires_an_attempt_before_timer_limit(self):
  from . import views
  self.quiz.due_at=timezone.now()-timedelta(seconds=1)
  self.quiz.save()
  attempt=QuizAttempt.objects.create(
   quiz=self.quiz,student=self.student,
   started_at=timezone.now()-timedelta(seconds=10),
  )
  request=self._request("post",{
   "attempt_id":str(attempt.pk),
   f"question_{self.mcq.pk}":str(self.correct.pk),
  })
  with self._scope_patches()[0], self._scope_patches()[1]:
   response=views.quiz_start(request,self.quiz.pk)
  attempt.refresh_from_db()
  self.assertEqual(response.status_code,302)
  self.assertEqual(attempt.status,"graded")
  self.assertEqual(attempt.mcq_score,Decimal("0"))


class LMSVideoAndProgressTests(LMSIntegrityTests):
 def test_lesson_accepts_secure_youtube_link(self):
  lesson=Lesson.objects.create(course=self.course,title="Video lesson",video_url="https://www.youtube.com/watch?v=abc123",order=1)
  self.assertEqual(lesson.video_embed_url,"https://www.youtube-nocookie.com/embed/abc123")

 def test_lesson_accepts_vimeo_link(self):
  lesson=Lesson.objects.create(course=self.course,title="Vimeo lesson",video_url="https://vimeo.com/123456",order=1)
  self.assertEqual(lesson.video_embed_url,"https://player.vimeo.com/video/123456")

 def test_lesson_rejects_untrusted_video_host(self):
  with self.assertRaises(ValidationError):
   Lesson.objects.create(course=self.course,title="Unsafe video",video_url="https://example.com/video.mp4",order=1)

 def test_student_can_have_only_one_completion_record_per_lesson(self):
  lesson=Lesson.objects.create(course=self.course,title="Read chapter",order=1)
  LessonProgress.objects.create(lesson=lesson,student=self.student)
  with self.assertRaises(ValidationError):
   LessonProgress.objects.create(lesson=lesson,student=self.student)

 def test_progress_rejects_student_from_another_class(self):
  other_level=ClassLevel.objects.create(school=self.school,name="Grade 6",education_stage="primary",order=6)
  other_section=ClassSection.objects.create(school=self.school,class_level=other_level,section_name="A",academic_year=self.year,campus=self.campus)
  other_user=get_user_model().objects.create_user(username="lms-other-student")
  other_member=SchoolUser.objects.create(user=other_user,school=self.school,role="student")
  other_student=Student.objects.create(user=other_user,school=self.school,school_user=other_member,admission_number="LMS-002",gender="M",address="",current_class=other_section)
  lesson=Lesson.objects.create(course=self.course,title="Restricted lesson",order=1)
  with self.assertRaises(ValidationError):
   LessonProgress.objects.create(lesson=lesson,student=other_student)


 def test_student_can_mark_published_lesson_complete(self):
  from django.contrib.messages.storage.fallback import FallbackStorage
  from django.contrib.sessions.backends.db import SessionStore
  from django.test import RequestFactory
  from unittest.mock import patch
  from . import views
  lesson=Lesson.objects.create(course=self.course,title="Published chapter",order=1,is_published=True)
  request=RequestFactory().post(f"/lms/lessons/{lesson.pk}/complete/")
  request.user=self.student_user
  request.session=SessionStore()
  request._messages=FallbackStorage(request)
  with patch("lms.views.get_default_school",return_value=self.school), patch("lms.views.user_can_access_module",return_value=True):
   response=views.lesson_complete(request,lesson.pk)
  self.assertEqual(response.status_code,302)
  self.assertTrue(LessonProgress.objects.filter(lesson=lesson,student=self.student).exists())

class LMSLessonMarkdownTests(LMSIntegrityTests):
 def test_lesson_markdown_renders_common_learning_formatting(self):
  from lms.templatetags.lms_markdown import render_markdown
  rendered=render_markdown("## Fractions\n\n**A half** is 1/2.\n\n- Numerator\n- Denominator")
  self.assertIn("<h2>Fractions</h2>",rendered)
  self.assertIn("<strong>A half</strong>",rendered)
  self.assertIn("<li>Numerator</li>",rendered)

 def test_lesson_markdown_strips_unsafe_html_and_javascript_links(self):
  from lms.templatetags.lms_markdown import render_markdown
  rendered=render_markdown('<img src=x onerror="alert(1)"><script>alert(2)</script> [click](javascript:alert(3))')
  self.assertNotIn("<img",rendered)
  self.assertNotIn("<script",rendered)
  self.assertNotIn("onerror",rendered)
  self.assertNotIn("javascript:",rendered)

class LMSVideoStorageGuardTests(LMSIntegrityTests):
 def test_enabled_form_accepts_a_direct_video_file_upload(self):
  from django.core.files.uploadedfile import SimpleUploadedFile
  from django.test import override_settings
  from .forms import LessonForm
  upload=SimpleUploadedFile("fractions.mp4",b"test-video-bytes",content_type="video/mp4")
  with override_settings(LMS_ALLOW_LOCAL_VIDEO_UPLOADS=True):
   form=LessonForm(
    data={"title":"Fractions video","content":"","video_url":"","order":"1","release_at":"","is_published":"on"},
    files={"video_file":upload},
    instance=Lesson(course=self.course),
   )
  self.assertTrue(form.is_valid(),form.errors)
  self.assertEqual(form.cleaned_data["video_file"].name,"fractions.mp4")

 def test_course_teacher_can_see_student_video_progress(self):
  from django.test import RequestFactory
  from unittest.mock import patch
  from schools.models import Campus
  from . import views
  lesson=Lesson.objects.create(course=self.course,title="Teacher-visible video",order=1,is_published=True)
  LessonProgress.objects.create(
   lesson=lesson,student=self.student,watched_seconds=90,duration_seconds=90,
   is_completed=True,completed_at=timezone.now(),
  )
  request=RequestFactory().get(f"/lms/courses/{self.course.pk}/")
  request.user=self.teacher_user
  with patch("lms.views._scope",return_value=(self.school,self.teacher,Campus.objects.filter(pk=self.campus.pk))):
   response=views.course_detail(request,self.course.pk)
  self.assertEqual(response.status_code,200)
  self.assertContains(response,"Learner video progress")
  self.assertContains(response,"100%")
  self.assertContains(response,"LMS-001")

 def test_student_playback_position_is_saved_for_resume(self):
  from django.test import RequestFactory
  from unittest.mock import patch
  from . import views
  lesson=Lesson.objects.create(course=self.course,title="Video chapter",order=1,is_published=True)
  lesson.video_file=SimpleUploadedFile("chapter.mp4",b"test-video-bytes",content_type="video/mp4")
  lesson.save(update_fields=["video_file"])
  request=RequestFactory().post(
   f"/lms/lessons/{lesson.pk}/progress/",
   {"watched_seconds":"83","duration_seconds":"240"},
  )
  request.user=self.student_user
  with patch("lms.views.get_default_school",return_value=self.school), patch("lms.views.user_can_access_module",return_value=True):
   response=views.lesson_progress_update(request,lesson.pk)
  self.assertEqual(response.status_code,200)
  progress=LessonProgress.objects.get(lesson=lesson,student=self.student)
  self.assertEqual(progress.watched_seconds,83)
  self.assertEqual(progress.duration_seconds,240)
  self.assertFalse(progress.is_completed)

 def test_playback_progress_cannot_be_saved_for_another_class(self):
  from django.test import RequestFactory
  from django.core.exceptions import PermissionDenied
  from unittest.mock import patch
  from . import views
  other_level=ClassLevel.objects.create(school=self.school,name="Grade 6",education_stage="primary",order=6)
  other_section=ClassSection.objects.create(school=self.school,class_level=other_level,section_name="A",academic_year=self.year,campus=self.campus)
  other_user=get_user_model().objects.create_user(username="lms-progress-outsider")
  other_member=SchoolUser.objects.create(user=other_user,school=self.school,role="student")
  Student.objects.create(user=other_user,school=self.school,school_user=other_member,admission_number="LMS-003",gender="M",address="",current_class=other_section)
  lesson=Lesson.objects.create(course=self.course,title="Restricted video",order=1,is_published=True)
  request=RequestFactory().post(f"/lms/lessons/{lesson.pk}/progress/",{"watched_seconds":"10","duration_seconds":"100"})
  request.user=other_user
  with patch("lms.views.get_default_school",return_value=self.school), patch("lms.views.user_can_access_module",return_value=True):
   with self.assertRaises(PermissionDenied):
    views.lesson_progress_update(request,lesson.pk)

 def test_playback_progress_rejects_position_beyond_duration(self):
  from django.test import RequestFactory
  from unittest.mock import patch
  from . import views
  lesson=Lesson.objects.create(course=self.course,title="Video chapter",order=1,is_published=True)
  request=RequestFactory().post(f"/lms/lessons/{lesson.pk}/progress/",{"watched_seconds":"101","duration_seconds":"100"})
  request.user=self.student_user
  with patch("lms.views.get_default_school",return_value=self.school), patch("lms.views.user_can_access_module",return_value=True):
   response=views.lesson_progress_update(request,lesson.pk)
  self.assertEqual(response.status_code,400)
  self.assertFalse(LessonProgress.objects.filter(lesson=lesson,student=self.student).exists())

 def test_lesson_completion_marks_existing_playback_record_complete(self):
  lesson=Lesson.objects.create(course=self.course,title="Video chapter",order=1,is_published=True)
  progress=LessonProgress.objects.create(lesson=lesson,student=self.student,watched_seconds=100,duration_seconds=100)
  from django.test import RequestFactory
  from django.contrib.messages.storage.fallback import FallbackStorage
  from django.contrib.sessions.backends.db import SessionStore
  from unittest.mock import patch
  from . import views
  request=RequestFactory().post(f"/lms/lessons/{lesson.pk}/complete/")
  request.user=self.student_user
  request.session=SessionStore()
  request._messages=FallbackStorage(request)
  with patch("lms.views.get_default_school",return_value=self.school), patch("lms.views.user_can_access_module",return_value=True):
   response=views.lesson_complete(request,lesson.pk)
  progress.refresh_from_db()
  self.assertEqual(response.status_code,302)
  self.assertTrue(progress.is_completed)
  self.assertIsNotNone(progress.completed_at)

 def test_local_video_upload_field_is_disabled_without_durable_storage(self):
  from django.test import override_settings
  from .forms import LessonForm
  with override_settings(LMS_ALLOW_LOCAL_VIDEO_UPLOADS=False):
   form=LessonForm()
  self.assertTrue(form.fields["video_file"].disabled)
  self.assertIn("durable media storage",form.fields["video_file"].help_text)

 def test_local_video_upload_field_can_be_enabled_after_storage_is_configured(self):
  from django.test import override_settings
  from .forms import LessonForm
  with override_settings(LMS_ALLOW_LOCAL_VIDEO_UPLOADS=True):
   form=LessonForm()
  self.assertFalse(form.fields["video_file"].disabled)

 def test_video_upload_picker_accepts_supported_video_formats(self):
  from django.test import override_settings
  from .forms import LessonForm
  with override_settings(LMS_ALLOW_LOCAL_VIDEO_UPLOADS=True):
   form=LessonForm()
  self.assertIn(".mp4",form.fields["video_file"].widget.attrs["accept"])
  self.assertIn(".webm",form.fields["video_file"].widget.attrs["accept"])
  self.assertIn(".ogv",form.fields["video_file"].widget.attrs["accept"])

class LMSMarkdownTemplateDiscoveryTests(TestCase):
 def test_video_player_saves_and_restores_student_playback_position(self):
  from django.template.loader import get_template
  template=get_template("lms/course_detail.html")
  self.assertIn("data-progress-url",template.template.source)
  self.assertIn("data-resume-seconds",template.template.source)
  self.assertIn('video.addEventListener("loadedmetadata"',template.template.source)
  self.assertIn("watched_seconds",template.template.source)
 def test_course_detail_template_loads_markdown_filter(self):
  from django.template.loader import get_template
  template=get_template("lms/course_detail.html")
  self.assertIsNotNone(template)

 def test_uploaded_video_player_marks_lesson_complete_when_playback_ends(self):
  from django.template.loader import get_template
  template=get_template("lms/course_detail.html")
  self.assertIn("data-lms-complete-on-ended",template.template.source)
  self.assertIn('video.addEventListener("ended"',template.template.source)
  self.assertIn('form[action*="/complete/"]',template.template.source)

 def test_external_video_embed_keeps_manual_completion_action(self):
  from django.template.loader import get_template
  template=get_template("lms/course_detail.html")
  self.assertIn("lesson.video_embed_url",template.template.source)
  self.assertIn("Mark as complete",template.template.source)
