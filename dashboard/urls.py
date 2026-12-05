from django.urls import path

from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('ask-data/', views.ask_data, name='ask_data'),
    path('history/', views.analysis_history, name='analysis_history'),
    path(
        'history/delete/<int:analysis_id>/',
        views.delete_analysis,
        name='delete_analysis',
    ),
]
