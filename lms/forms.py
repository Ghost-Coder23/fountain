from django import forms
from django.conf import settings
from .models import LearningCourse,Lesson,Assignment,Submission
from academics.models import ClassSection,Subject
from schools.models import Campus,SchoolUser

class CourseForm(forms.ModelForm):
 class Meta:
  model=LearningCourse
  fields=("campus","class_section","subject","teacher","title","code","description","is_published")
 def __init__(self,*args,**kwargs):
  school=kwargs.pop("school"); campuses=kwargs.pop("campuses")
  super().__init__(*args,**kwargs)
  self.fields["campus"].queryset=campuses
  self.fields["class_section"].queryset=ClassSection.objects.filter(school=school,campus__in=campuses)
  self.fields["subject"].queryset=Subject.objects.filter(school=school)
  self.fields["teacher"].queryset=SchoolUser.objects.filter(school=school,is_active=True,role="teacher")

class LessonForm(forms.ModelForm):
 def clean(self):
  cleaned=super().clean()
  if cleaned.get("video_file") and cleaned.get("video_url"):
   raise forms.ValidationError("Choose either an uploaded video or an external video link, not both.")
  return cleaned

 class Meta:
  model=Lesson
  fields=("title","content","video_file","video_url","resource","order","release_at","is_published")
  widgets={
   "release_at":forms.DateTimeInput(attrs={"type":"datetime-local"}),
   "content":forms.Textarea(attrs={
    "rows":12,"class":"form-control lms-markdown-input",
    "placeholder":"## Learning objectives\n\nExplain the topic, add examples and list key points...",
    "data-lms-markdown":"true","spellcheck":"true",
   }),
  }
 def __init__(self,*args,**kwargs):
  super().__init__(*args,**kwargs)
  self.fields["content"].label="Lesson content"
  self.fields["content"].help_text="Write lesson notes using the formatting toolbar. Markdown headings, bold, italic, lists, links and code are supported. Unsafe HTML is removed before students see the lesson."
  self.fields["video_file"].label="Upload a video"
  self.fields["video_file"].help_text="MP4, WebM or OGV video; maximum 500 MB."
  if not getattr(settings,"LMS_ALLOW_LOCAL_VIDEO_UPLOADS",False):
   self.fields["video_file"].disabled=True
   self.fields["video_file"].help_text="Video file uploads are disabled until durable media storage is configured. Add a secure YouTube or Vimeo link instead."
  self.fields["video_url"].label="External video link"
  self.fields["video_url"].help_text="Use a YouTube or Vimeo HTTPS link. Do not fill this if uploading a video."

class AssignmentForm(forms.ModelForm):
 class Meta:
  model=Assignment
  fields=("title","instructions","due_at","max_score","allow_late_submissions","is_published")
  widgets={"due_at":forms.DateTimeInput(attrs={"type":"datetime-local"})}

class SubmissionForm(forms.ModelForm):
 class Meta:
  model=Submission
  fields=("response_text","attachment")

from .models import Quiz,QuizQuestion
class QuizForm(forms.ModelForm):
 class Meta:
  model=Quiz
  fields=("title","instructions","available_from","due_at","time_limit_minutes","max_attempts","is_published")
  widgets={"available_from":forms.DateTimeInput(attrs={"type":"datetime-local"}),"due_at":forms.DateTimeInput(attrs={"type":"datetime-local"})}
class QuizQuestionForm(forms.ModelForm):
 class Meta:
  model=QuizQuestion
  fields=("prompt","question_type","points","order")
