from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone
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
    order=models.PositiveIntegerField(default=1)
    release_at=models.DateTimeField(null=True,blank=True)
    is_published=models.BooleanField(default=False)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering=("order","id")
        constraints=[models.UniqueConstraint(fields=("course","order"),name="unique_lms_lesson_order")]
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)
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
        if course and (self.student.school_id!=course.school_id or self.student.current_class_id!=course.class_section_id):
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
        if self.quiz_id and self.student_id:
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
