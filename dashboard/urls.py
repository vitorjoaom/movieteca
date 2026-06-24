from django.urls import path
from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('genres/', views.genres, name='genres'),
    path('financial/', views.financial, name='financial'),
    path('audience/', views.audience, name='audience'),
    path('explorer/', views.explorer, name='explorer'),
]
