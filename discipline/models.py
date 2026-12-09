from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from schools.models import Campus,School,SchoolUser
from academics.models import Student

class DisciplineCase(models.Model):
    CATEGORY_CHOICES=[("attendance","Attendance"),("behaviour","Behaviour"),("bullying","Bullying"),("property","Property damage"),("academic","Academic misconduct"),("safeguarding","Safeguarding"),("other","Other")]
    SEVERITY_CHOICES=[("low","Low"),("medium","Medium"),("high","High"),("critical","Critical")]
    STATUS_CHOICES=[("open","Open"),("in_review","Under review"),("resolved","Resolved")]
    school=models.ForeignKey(School,on_delete=models.CASCADE,related_name="discipline_cases")
    campus=models.ForeignKey(Campus,on_delete=models.PROTECT,related_name="discipline_cases")
    student=models.ForeignKey(Student,on_delete=models.PROTECT,related_name="discipline_cases")
    incident_date=models.DateField()
    category=models.CharField(max_length=16,choices=CATEGORY_CHOICES)
    severity=models.CharField(max_length=12,choices=SEVERITY_CHOICES,default="low")
    description=models.TextField()
    immediate_action=models.TextField(blank=True)
    status=models.CharField(max_length=12,choices=STATUS_CHOICES,default="open")
    restricted=models.BooleanField(default=True)
    guardian_notified=models.BooleanField(default=False)
    guardian_notified_at=models.DateTimeField(null=True,blank=True)
    reported_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL,related_name="reported_discipline_cases")
    resolved_at=models.DateTimeField(null=True,blank=True)
    resolution_notes=models.TextField(blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta: ordering=("-incident_date","-created_at")
    def clean(self):
        if self.campus_id and self.campus.school_id!=self.school_id: raise ValidationError({"campus":"Campus must belong to this school."})
        if self.student_id and self.student.school_id!=self.school_id: raise ValidationError({"student":"Student must belong to this school."})
        if self.student_id and self.student.current_class_id and self.student.current_class.campus_id!=self.campus_id: raise ValidationError({"student":"Student must belong to the selected campus."})
        if self.reported_by_id and not SchoolUser.objects.filter(user_id=self.reported_by_id,school_id=self.school_id,is_active=True).exists(): raise ValidationError({"reported_by":"Reporter must be an active member of this school."})
        if self.guardian_notified and not self.guardian_notified_at: raise ValidationError({"guardian_notified_at":"Record when the guardian was notified."})
        if self.status=="resolved" and not self.resolved_at: raise ValidationError({"resolved_at":"Resolved cases need a resolution timestamp."})
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)

class DisciplineIntervention(models.Model):
    case=models.ForeignKey(DisciplineCase,on_delete=models.CASCADE,related_name="interventions")
    action_type=models.CharField(max_length=100)
    notes=models.TextField(blank=True)
    assigned_to=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL,related_name="discipline_interventions")
    due_date=models.DateField(null=True,blank=True)
    completed_at=models.DateTimeField(null=True,blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta: ordering=("due_date","created_at")
    def clean(self):
        if self.assigned_to_id and not SchoolUser.objects.filter(user_id=self.assigned_to_id,school_id=self.case.school_id,is_active=True).exists(): raise ValidationError({"assigned_to":"Assignee must be an active member of this school."})
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)
