from django.db import models
from django.core.exceptions import ValidationError
from django.contrib.auth.models import User
from schools.models import School, SchoolUser

class Conversation(models.Model):
    """A chat thread between participants in a school context"""
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='conversations')
    participants = models.ManyToManyField(User, related_name='conversations')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        participant_names = ", ".join([u.username for u in self.participants.all()])
        return f"Conversation in {self.school.name} between {participant_names}"

    def get_last_message(self):
        return self.messages.order_by('-created_at').first()

    def get_other_participant(self, user):
        """Returns the other participant in the conversation"""
        return self.participants.exclude(id=user.id).first()

class Message(models.Model):
    """Individual chat message"""
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name='messages')
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sent_messages')
    body = models.TextField()
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def clean(self):
        if not self.conversation_id or not self.sender_id:
            return
        if not self.conversation.participants.filter(pk=self.sender_id).exists():
            raise ValidationError({"sender": "The sender must be a participant in this conversation."})
        if not SchoolUser.objects.filter(
            user_id=self.sender_id, school_id=self.conversation.school_id, is_active=True
        ).exists():
            raise ValidationError({"sender": "The sender must be an active member of the conversation school."})
        active_user_ids = SchoolUser.objects.filter(
            school_id=self.conversation.school_id, is_active=True
        ).values_list("user_id", flat=True)
        if self.conversation.participants.exclude(pk__in=active_user_ids).exists():
            raise ValidationError("Every conversation participant must be an active member of its school.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"From {self.sender.username} at {self.created_at}"
