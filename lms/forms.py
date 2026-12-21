from django import forms
from django.conf import settings
from .models import LearningCourse,Lesson,Assignment,Submission
from academics.models import ClassSection,Subject
from schools.models import Campus,SchoolUser

# datetime-local inputs only accept this format, so it is needed to keep the
# saved value on the edit screens.
def _datetime_input():
 return forms.DateTimeInput(attrs={"type":"datetime-local"},format="%Y-%m-%dT%H:%M")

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
  self.fields["teacher"].queryset=SchoolUser.objects.filter(school=school,is_active=True,role="teacher").select_related("user")
  self.fields["teacher"].label_from_instance=lambda member: member.user.get_full_name() or member.user.username
  self.instance.school=school
 def clean_code(self):
  code=self.cleaned_data["code"].strip()
  if LearningCourse.objects.filter(school=self.instance.school,code=code).exclude(pk=self.instance.pk).exists():
   raise forms.ValidationError("Another course already uses this code.")
  return code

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
   "release_at":_datetime_input(),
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
  self.fields["video_file"].label="Upload a video file"
  self.fields["video_file"].widget.attrs.update({"accept":"video/mp4,video/webm,video/ogg,.mp4,.webm,.ogv"})
  self.fields["video_file"].help_text="Upload MP4, WebM or OGV directly (maximum 500 MB). On the staging test service, files use temporary local storage and may be cleared by a redeploy or restart."
  if not getattr(settings,"LMS_ALLOW_LOCAL_VIDEO_UPLOADS",False):
   self.fields["video_file"].disabled=True
   self.fields["video_file"].help_text="Video file uploads are disabled until durable media storage is configured. Add a secure YouTube or Vimeo link instead."
  self.fields["video_url"].label="External video link"
  self.fields["video_url"].help_text="Use a YouTube or Vimeo HTTPS link. Do not fill this if uploading a video."
 def clean_order(self):
  order=self.cleaned_data["order"]
  if Lesson.objects.filter(course=self.instance.course_id,order=order).exclude(pk=self.instance.pk).exists():
   raise forms.ValidationError("Another lesson in this course already has this position.")
  return order

class AssignmentForm(forms.ModelForm):
 class Meta:
  model=Assignment
  fields=("title","instructions","due_at","max_score","allow_late_submissions","is_published")
  widgets={"due_at":_datetime_input()}

class SubmissionForm(forms.ModelForm):
 class Meta:
  model=Submission
  fields=("response_text","attachment")
 def clean(self):
  cleaned=super().clean()
  if not (cleaned.get("response_text") or "").strip() and not cleaned.get("attachment"):
   raise forms.ValidationError("Write an answer or attach a file before submitting.")
  return cleaned

from .models import Quiz,QuizQuestion
class QuizForm(forms.ModelForm):
 class Meta:
  model=Quiz
  fields=("title","instructions","available_from","due_at","time_limit_minutes","max_attempts","is_published")
  widgets={"available_from":_datetime_input(),"due_at":_datetime_input()}
 def __init__(self,*args,**kwargs):
  super().__init__(*args,**kwargs)
  if not self.instance.pk:
   # A new quiz has no questions, so it cannot be published yet.
   del self.fields["is_published"]
 def clean_is_published(self):
  published=self.cleaned_data["is_published"]
  if published and not self.instance.questions.exists():
   raise forms.ValidationError("Add at least one question before publishing this quiz.")
  return published

class QuizQuestionForm(forms.ModelForm):
 choices=forms.CharField(required=False,label="Answer options",help_text="One per line. Multiple choice only.",widget=forms.Textarea(attrs={"rows":4,"placeholder":"Option A\nOption B\nOption C"}))
 correct_choice=forms.IntegerField(required=False,min_value=1,initial=1,label="Correct option number",help_text="1 is the first option. Multiple choice only.")
 class Meta:
  model=QuizQuestion
  fields=("prompt","question_type","points","order")
 def __init__(self,*args,**kwargs):
  super().__init__(*args,**kwargs)
  if self.instance.pk:
   options=list(self.instance.choices.all())
   self.fields["choices"].initial="\n".join(option.text for option in options)
   self.fields["correct_choice"].initial=next((i for i,option in enumerate(options,1) if option.is_correct),1)
 def clean_order(self):
  order=self.cleaned_data["order"]
  if QuizQuestion.objects.filter(quiz=self.instance.quiz_id,order=order).exclude(pk=self.instance.pk).exists():
   raise forms.ValidationError("Another question in this quiz already has this position.")
  return order
 def clean(self):
  cleaned=super().clean()
  if cleaned.get("question_type")==QuizQuestion.MCQ:
   options=[line.strip() for line in (cleaned.get("choices") or "").splitlines() if line.strip()]
   if len(options)<2: self.add_error("choices","Add at least two options, one per line.")
   elif any(len(option)>500 for option in options): self.add_error("choices","Each option must be 500 characters or fewer.")
   elif not cleaned.get("correct_choice") or cleaned["correct_choice"]>len(options): self.add_error("correct_choice",f"Choose an option number from 1 to {len(options)}.")
   cleaned["options"]=options
  return cleaned
