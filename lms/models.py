from datetime import timedelta
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from urllib.parse import urlparse
from academics.models import ClassSection, Student, Subject
from schools.models import Campus, School, SchoolUser

class LearningCourse(models.Model):
    school=models.ForeignKey(School,on_delete=models.CASCADE,related_name="learning_courses")
    campus=models.ForeignKey(Campus,on_delete=models.PROTECT,related_name="learning_courses")
    class_section=models.ForeignKey(ClassSection,on_delete=models.PROTECT,related_name="learning_courses")
    subject=models.ForeignKey(Subject,on_delete=models.PROTECT,related_name="learning_courses")
    teacher=models.ForeignKey(SchoolUser,on_delete=models.PROTECT,related_name="learning_courses")
    title=models.CharField(max_length=180)
    code=models.CharField(max_length=40)
    description=models.TextField(blank=True)
    is_published=models.BooleanField(default=False)
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        ordering=("class_section__class_level__order","subject__name","title")
        constraints=[models.UniqueConstraint(fields=("school","code"),name="unique_lms_course_code_per_school")]
    def clean(self):
        if self.campus_id and self.campus.school_id!=self.school_id: raise ValidationError({"campus":"Campus must belong to this school."})
        if self.class_section_id and (self.class_section.school_id!=self.school_id or self.class_section.campus_id!=self.campus_id): raise ValidationError({"class_section":"Class must belong to the selected school and campus."})
        if self.subject_id and self.subject.school_id!=self.school_id: raise ValidationError({"subject":"Subject must belong to this school."})
        if self.teacher_id and (self.teacher.school_id!=self.school_id or self.teacher.role!="teacher"): raise ValidationError({"teacher":"Select a teacher from this school."})
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)
    def __str__(self): return f"{self.title} · {self.class_section}"

class Lesson(models.Model):
    course=models.ForeignKey(LearningCourse,on_delete=models.CASCADE,related_name="lessons")
    title=models.CharField(max_length=180)
    content=models.TextField(blank=True)
    resource=models.FileField(upload_to="lms/lessons/",blank=True)
    video_file=models.FileField(upload_to="lms/videos/",blank=True,validators=[FileExtensionValidator(allowed_extensions=["mp4","webm","ogv"])])
    video_url=models.URLField(blank=True,help_text="Optional YouTube or Vimeo link.")
    order=models.PositiveIntegerField(default=1)
    release_at=models.DateTimeField(null=True,blank=True)
    is_published=models.BooleanField(default=False)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering=("order","id")
        constraints=[models.UniqueConstraint(fields=("course","order"),name="unique_lms_lesson_order")]
    def clean(self):
        super().clean()
        if self.video_file and self.video_file.size > 500 * 1024 * 1024:
            raise ValidationError({"video_file":"Video files must be 500 MB or smaller."})
        if self.video_file and self.video_url:
            raise ValidationError("Choose either an uploaded video or an external video link, not both.")
        if self.video_url:
            parsed=urlparse(self.video_url)
            host=(parsed.hostname or "").lower()
            allowed={"youtube.com","www.youtube.com","m.youtube.com","youtu.be","vimeo.com","www.vimeo.com","player.vimeo.com"}
            if parsed.scheme!="https" or not any(host==domain or host.endswith("."+domain) for domain in allowed):
                raise ValidationError({"video_url":"Use a secure YouTube or Vimeo video link."})
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)
    @property
    def video_embed_url(self):
        if not self.video_url: return ""
        parsed=urlparse(self.video_url)
        host=(parsed.hostname or "").lower()
        if host=="youtu.be":
            video_id=parsed.path.strip("/")
            return f"https://www.youtube-nocookie.com/embed/{video_id}" if video_id else ""
        if host.endswith("youtube.com"):
            video_id=(parsed.path.split("/embed/")[-1].split("/")[0] if "/embed/" in parsed.path else "")
            if not video_id:
                from urllib.parse import parse_qs
                video_id=parse_qs(parsed.query).get("v",[""])[0]
            return f"https://www.youtube-nocookie.com/embed/{video_id}" if video_id else ""
        if host.endswith("vimeo.com"):
            video_id=parsed.path.strip("/").split("/")[-1]
            return f"https://player.vimeo.com/video/{video_id}" if video_id.isdigit() else ""
        return ""
    @property
    def is_available(self): return self.is_published and (not self.release_at or self.release_at<=timezone.now())

class Assignment(models.Model):
    course=models.ForeignKey(LearningCourse,on_delete=models.CASCADE,related_name="assignments")
    title=models.CharField(max_length=180)
    instructions=models.TextField()
    due_at=models.DateTimeField()
    max_score=models.DecimalField(max_digits=8,decimal_places=2,default=100,validators=[MinValueValidator(0.01)])
    allow_late_submissions=models.BooleanField(default=False)
    is_published=models.BooleanField(default=False)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta: ordering=("-due_at",)
    def clean(self):
        if self.max_score is not None and self.max_score<=0: raise ValidationError({"max_score":"Maximum score must be greater than zero."})
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)

class Submission(models.Model):
    STATUS_CHOICES=[("submitted","Submitted"),("graded","Graded")]
    assignment=models.ForeignKey(Assignment,on_delete=models.CASCADE,related_name="submissions")
    student=models.ForeignKey(Student,on_delete=models.PROTECT,related_name="lms_submissions")
    response_text=models.TextField(blank=True)
    attachment=models.FileField(upload_to="lms/submissions/",blank=True)
    submitted_at=models.DateTimeField(default=timezone.now)
    status=models.CharField(max_length=12,choices=STATUS_CHOICES,default="submitted")
    score=models.DecimalField(max_digits=8,decimal_places=2,null=True,blank=True)
    feedback=models.TextField(blank=True)
    graded_by=models.ForeignKey(SchoolUser,null=True,blank=True,on_delete=models.SET_NULL,related_name="graded_lms_submissions")
    graded_at=models.DateTimeField(null=True,blank=True)
    class Meta:
        ordering=("-submitted_at",)
        constraints=[models.UniqueConstraint(fields=("assignment","student"),name="unique_lms_submission_per_student")]
    def clean(self):
        course=self.assignment.course if self.assignment_id else None
        # Enrolment matters when the work is handed in; it may still be graded
        # after the student has moved to another class.
        if course and self._state.adding and (self.student.school_id!=course.school_id or self.student.current_class_id!=course.class_section_id):
            raise ValidationError({"student":"Student must be enrolled in this course's class and school."})
        if self.score is not None and (self.score<0 or self.score>self.assignment.max_score):
            raise ValidationError({"score":"Score must be between zero and the assignment maximum."})
        if self.status=="graded" and (self.score is None or self.graded_at is None):
            raise ValidationError("A graded submission requires a score and grading timestamp.")
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)

class Quiz(models.Model):
    course=models.ForeignKey(LearningCourse,on_delete=models.CASCADE,related_name="quizzes")
    title=models.CharField(max_length=180)
    instructions=models.TextField(blank=True)
    available_from=models.DateTimeField(null=True,blank=True)
    due_at=models.DateTimeField(null=True,blank=True)
    time_limit_minutes=models.PositiveIntegerField(default=0,help_text="Zero means no time limit.")
    max_attempts=models.PositiveIntegerField(default=1)
    is_published=models.BooleanField(default=False)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta: ordering=("-created_at",)
    def clean(self):
        if self.available_from and self.due_at and self.due_at<=self.available_from: raise ValidationError({"due_at":"The deadline must be after availability."})
        if self.max_attempts<1: raise ValidationError({"max_attempts":"At least one attempt is required."})
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)
    def attempt_deadline(self,attempt):
        """When an attempt closes: the time limit or the quiz deadline, whichever is first."""
        limits=[]
        if self.time_limit_minutes: limits.append(attempt.started_at+timedelta(minutes=self.time_limit_minutes))
        if self.due_at: limits.append(self.due_at)
        return min(limits) if limits else None
    @property
    def total_marks(self): return sum((q.points for q in self.questions.all()), start=0)

class QuizQuestion(models.Model):
    MCQ="mcq"; WRITTEN="written"
    TYPE_CHOICES=[(MCQ,"Multiple choice"),(WRITTEN,"Written response")]
    quiz=models.ForeignKey(Quiz,on_delete=models.CASCADE,related_name="questions")
    prompt=models.TextField()
    question_type=models.CharField(max_length=10,choices=TYPE_CHOICES,default=MCQ)
    points=models.DecimalField(max_digits=7,decimal_places=2,default=1,validators=[MinValueValidator(0.01)])
    order=models.PositiveIntegerField(default=1)
    class Meta:
        ordering=("order","id")
        constraints=[models.UniqueConstraint(fields=("quiz","order"),name="unique_lms_quiz_question_order")]
    def clean(self):
        if self.points<=0: raise ValidationError({"points":"Question points must be positive."})
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)

class QuizChoice(models.Model):
    question=models.ForeignKey(QuizQuestion,on_delete=models.CASCADE,related_name="choices")
    text=models.CharField(max_length=500)
    is_correct=models.BooleanField(default=False)
    order=models.PositiveIntegerField(default=1)
    class Meta: ordering=("order","id")
    def clean(self):
        if self.question_id and self.question.question_type!=QuizQuestion.MCQ: raise ValidationError("Written questions cannot have choices.")
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)

class QuizAttempt(models.Model):
    quiz=models.ForeignKey(Quiz,on_delete=models.CASCADE,related_name="attempts")
    student=models.ForeignKey(Student,on_delete=models.PROTECT,related_name="lms_quiz_attempts")
    started_at=models.DateTimeField(default=timezone.now)
    submitted_at=models.DateTimeField(null=True,blank=True)
    mcq_score=models.DecimalField(max_digits=9,decimal_places=2,default=0)
    written_score=models.DecimalField(max_digits=9,decimal_places=2,null=True,blank=True)
    status=models.CharField(max_length=12,choices=[("in_progress","In progress"),("submitted","Submitted"),("graded","Graded")],default="in_progress")
    class Meta: ordering=("-started_at",)
    def clean(self):
        if self.quiz_id and self.student_id and self._state.adding:
            course=self.quiz.course
            if self.student.school_id!=course.school_id or self.student.current_class_id!=course.class_section_id: raise ValidationError({"student":"Student must belong to the quiz course's class."})
        if self.status!="in_progress" and not self.submitted_at: raise ValidationError("A submitted attempt requires a timestamp.")
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)
    @property
    def score(self):
        if self.answers.filter(question__question_type=QuizQuestion.WRITTEN,awarded_points__isnull=True).exists(): return None
        return self.mcq_score+sum((a.awarded_points or 0 for a in self.answers.filter(question__question_type=QuizQuestion.WRITTEN)),start=0)

class QuizAnswer(models.Model):
    attempt=models.ForeignKey(QuizAttempt,on_delete=models.CASCADE,related_name="answers")
    question=models.ForeignKey(QuizQuestion,on_delete=models.PROTECT,related_name="answers")
    selected_choice=models.ForeignKey(QuizChoice,null=True,blank=True,on_delete=models.PROTECT,related_name="selected_answers")
    response_text=models.TextField(blank=True)
    awarded_points=models.DecimalField(max_digits=8,decimal_places=2,null=True,blank=True)
    feedback=models.TextField(blank=True)
    graded_by=models.ForeignKey(SchoolUser,null=True,blank=True,on_delete=models.SET_NULL,related_name="graded_lms_quiz_answers")
    graded_at=models.DateTimeField(null=True,blank=True)
    class Meta: constraints=[models.UniqueConstraint(fields=("attempt","question"),name="unique_lms_quiz_answer")]
    def clean(self):
        if self.attempt_id and self.question_id and self.attempt.quiz_id!=self.question.quiz_id: raise ValidationError("Question must belong to this quiz.")
        if self.selected_choice_id and self.selected_choice.question_id!=self.question_id: raise ValidationError({"selected_choice":"Select an option from this question."})
        if self.question_id and self.question.question_type==QuizQuestion.WRITTEN and self.selected_choice_id: raise ValidationError("Written answers cannot select choices.")
        if self.question_id and self.question.question_type==QuizQuestion.MCQ and self.response_text: raise ValidationError("MCQ answers must use a choice.")
        if self.awarded_points is not None and (self.awarded_points<0 or self.awarded_points>self.question.points): raise ValidationError({"awarded_points":"Score must be within the question maximum."})
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)


class LessonProgress(models.Model):
    """Playback position and completion state for one student and lesson."""
    lesson=models.ForeignKey(Lesson,on_delete=models.CASCADE,related_name="progress_records")
    student=models.ForeignKey(Student,on_delete=models.CASCADE,related_name="lms_lesson_progress")
    watched_seconds=models.PositiveIntegerField(default=0)
    duration_seconds=models.PositiveIntegerField(default=0)
    is_completed=models.BooleanField(default=False)
    completed_at=models.DateTimeField(null=True,blank=True)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=("lesson","student"),name="unique_lms_lesson_progress")]
        ordering=("-updated_at",)
    def clean(self):
        if self.lesson_id and self.student_id:
            course=self.lesson.course
            if self.student.school_id!=course.school_id or self.student.current_class_id!=course.class_section_id:
                raise ValidationError("Student must be enrolled in the lesson course's class.")
        if self.duration_seconds and self.watched_seconds>self.duration_seconds:
            raise ValidationError({"watched_seconds":"Playback position cannot exceed the video duration."})
        if self.is_completed and not self.completed_at:
            self.completed_at=timezone.now()
    def save(self,*args,**kwargs):
        self.full_clean()
        return super().save(*args,**kwargs)
