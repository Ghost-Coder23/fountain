from django.urls import path
from . import views

app_name = 'messaging'

urlpatterns = [
    path('', views.conversation_list, name='list'),
    path('<int:conversation_id>/', views.chat_view, name='chat'),
    path('start/<int:user_id>/', views.start_conversation, name='start'),
    path('<int:conversation_id>/messages/', views.get_messages_ajax, name='get_messages'),
    path('channels/<str:channel>/save/', views.save_channel_configuration, name='save_channel'),
    path('channels/<str:channel>/test/', views.test_channel_connection, name='test_channel'),
    path('templates/create/', views.create_message_template, name='create_template'),
    path('campaigns/create/', views.create_campaign, name='create_campaign'),
    path('campaigns/<int:campaign_id>/send/', views.send_campaign, name='send_campaign'),
    path('consent/save/', views.save_communication_consent, name='save_consent'),
]
