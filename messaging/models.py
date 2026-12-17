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


class ChannelConfiguration(models.Model):
    CHANNELS = [(key, label) for key, label in (
        ("whatsapp", "WhatsApp"), ("sms", "SMS"), ("email", "Email")
    )]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="message_channels")
    channel = models.CharField(max_length=16, choices=CHANNELS)
    provider = models.CharField(max_length=80, blank=True)
    sender_identity = models.CharField(max_length=180, blank=True)
    is_enabled = models.BooleanField(default=False)
    encrypted_credentials = models.TextField(blank=True, editable=False)
    credentials_updated_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("school", "channel"), name="unique_school_message_channel")
        ]
        ordering = ("channel",)

    def set_credentials(self, value):
        import base64
        import hashlib
        from cryptography.fernet import Fernet
        from django.conf import settings
        from django.utils import timezone
        key = base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest())
        self.encrypted_credentials = Fernet(key).encrypt(value.encode("utf-8")).decode("ascii") if value else ""
        self.credentials_updated_at = timezone.now() if value else None

    @property
    def admissions_portal_body_url_parameter_enabled(self):
        try:
            import json
            value = json.loads(self.get_credentials() or "{}")
            return bool(value.get("admissions_portal_body_url_parameter"))
        except (TypeError, ValueError, AttributeError):
            return False

    def get_credentials(self):
        if not self.encrypted_credentials:
            return ""
        import base64
        import hashlib
        from cryptography.fernet import Fernet, InvalidToken
        from django.conf import settings
        key = base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest())
        try:
            return Fernet(key).decrypt(self.encrypted_credentials.encode("ascii")).decode("utf-8")
        except InvalidToken:
            return ""


class MessageTemplate(models.Model):
    CHANNELS = [("whatsapp", "WhatsApp"), ("sms", "SMS"), ("email", "Email")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="message_templates")
    name = models.CharField(max_length=120)
    channel = models.CharField(max_length=16, choices=CHANNELS)
    subject = models.CharField(max_length=180, blank=True)
    body = models.TextField()
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(fields=("school", "name", "channel"), name="unique_school_message_template")
        ]

    def __str__(self):
        return f"{self.name} ({self.get_channel_display()})"


class MessageCampaign(models.Model):
    STATUSES = [
        ("draft", "Draft - awaiting approval"),
        ("blocked", "Blocked - consent or provider issue"),
        ("queued", "Queued"),
        ("sending", "Sending"),
        ("sent", "Sent"),
        ("partial", "Partially sent"),
        ("failed", "Failed"),
    ]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="message_campaigns")
    title = models.CharField(max_length=160)
    channel = models.CharField(max_length=16, choices=MessageTemplate.CHANNELS)
    template = models.ForeignKey(MessageTemplate, on_delete=models.PROTECT, related_name="campaigns")
    recipients = models.JSONField(default=list, help_text="Explicit recipient addresses supplied by an authorised user.")
    status = models.CharField(max_length=16, choices=STATUSES, default="draft")
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="created_message_campaigns")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)


class MessageDelivery(models.Model):
    STATUSES = [
        ("pending", "Pending"),
        ("sent", "Sent"),
        ("delivered", "Delivered"),
        ("failed", "Failed"),
    ]
    campaign = models.ForeignKey(MessageCampaign, on_delete=models.CASCADE, related_name="deliveries")
    recipient = models.CharField(max_length=254)
    status = models.CharField(max_length=16, choices=STATUSES, default="pending")
    provider_reference = models.CharField(max_length=180, blank=True)
    error_message = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("campaign", "recipient"),
                name="unique_campaign_recipient_delivery",
            )
        ]

class CommunicationConsent(models.Model):
    CHANNELS = MessageTemplate.CHANNELS
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="communication_consents")
    channel = models.CharField(max_length=16, choices=CHANNELS)
    recipient = models.CharField(max_length=254)
    is_granted = models.BooleanField(default=False)
    consent_source = models.CharField(max_length=180, blank=True)
    recorded_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="recorded_communication_consents")
    recorded_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("channel", "recipient")
        constraints = [
            models.UniqueConstraint(
                fields=("school", "channel", "recipient"),
                name="unique_school_channel_recipient_consent",
            )
        ]

    def __str__(self):
        return f"{self.get_channel_display()} consent for {self.recipient}"

