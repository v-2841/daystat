from django.urls import path

from capital import views


app_name = 'capital'
urlpatterns = [
    path('', views.overview, name='overview'),
    path('records/', views.snapshots, name='snapshots'),
    path('records/new/', views.snapshot_new, name='snapshot_new'),
    path('records/<int:pk>/', views.snapshot, name='snapshot'),
    path('records/<int:pk>/edit/', views.snapshot_edit, name='snapshot_edit'),
    path('records/<int:pk>/delete/', views.snapshot_delete,
         name='snapshot_delete'),
    path('rates/', views.rates_api, name='rates_api'),
    path('assets/', views.assets, name='assets'),
    path('assets/search/', views.asset_search_api, name='asset_search_api'),
    path('assets/check/', views.asset_check_api, name='asset_check_api'),
    path('assets/<int:pk>/', views.asset_edit, name='asset_edit'),
    path('assets/<int:pk>/delete/', views.asset_delete, name='asset_delete'),
]
