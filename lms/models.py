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
