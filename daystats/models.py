from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


User = get_user_model()


class Daystat(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='daystats',
        verbose_name='Пользователь',
    )
    date = models.DateField(
        verbose_name='Дата',
    )
    week = models.PositiveSmallIntegerField(
        editable=False,
        validators=[
            MaxValueValidator(53),
        ],
        verbose_name='Неделя',
    )
    calories = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        # a 0 typed by mistake would read as «no record» on some screens
        # and pull down the averages and the chart on others
        validators=[
            MinValueValidator(1),
            MaxValueValidator(5000),
        ],
        verbose_name='Количество калорий, ккал',
    )
    weight = models.FloatField(
        null=True,
        blank=True,
        validators=[
            MinValueValidator(20),
            MaxValueValidator(250),
        ],
        verbose_name='Вес, кг',
    )
    period_start = models.BooleanField(
        default=False,
        verbose_name='Начало цикла',
    )

    class Meta:
        ordering = ['-date', 'user']
        verbose_name = 'Статистика за день'
        verbose_name_plural = 'Статистики за день'
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'date'],
                name='One user can only have one record per day',
            )
        ]

    def __str__(self):
        return f'{self.user} | {self.date.strftime("%d %B %Y г.")}'

    def save(self, *args, **kwargs):
        self.week = self.date.isocalendar().week
        super().save(*args, **kwargs)


def alphabetical(name):
    """Sort key for a name: SQLite compares code points, which puts
    lowercase after every capital and «Ё» before «А»."""
    return name.casefold().replace('ё', 'е')


class ExpenseCategory(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='expense_categories',
        verbose_name='Пользователь',
    )
    name = models.CharField(
        max_length=64,
        verbose_name='Название',
    )

    # where the expenses with neither a category nor a note go
    NONE = 'Без категории'

    class Meta:
        ordering = ['name', 'user']
        verbose_name = 'Категория расходов'
        verbose_name_plural = 'Категории расходов'
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'name'],
                name='One user can only have one category with a name',
            )
        ]

    def __str__(self):
        return self.name

    def clean(self):
        # compared as the summaries join them: «Все» and «Всё» are one line
        taken = ExpenseCategory.objects.filter(
            user_id=self.user_id,
        ).exclude(pk=self.pk).values_list('name', flat=True)
        if alphabetical(self.name) in map(alphabetical, [self.NONE, *taken]):
            raise ValidationError({'name': 'Такая категория уже есть'})


class Expense(models.Model):
    value = models.PositiveIntegerField(
        verbose_name='Сумма',
    )
    # optional: the expenses recorded before categories have none,
    # and deleting a category keeps its expenses
    category = models.ForeignKey(
        ExpenseCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='expenses',
        verbose_name='Категория',
    )
    note = models.CharField(
        max_length=128,
        blank=True,
        null=True,
        verbose_name='Примечание',
    )
    # a very large purchase would dwarf the weekly totals; the monthly
    # summary still counts it
    excluded_from_week = models.BooleanField(
        default=False,
        verbose_name='Не учитывать за неделю',
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='expenses',
        verbose_name='Пользователь',
    )
    created_at = models.DateTimeField(
        default=timezone.now,
        verbose_name='Время создания',
    )

    class Meta:
        ordering = ['-created_at', 'user']
        verbose_name = 'Расход'
        verbose_name_plural = 'Расходы'

    def __str__(self):
        local_time = timezone.localtime(self.created_at)
        return f'{self.user} | {local_time.strftime("%d %B %Y г. %H:%M")}'

    def clean(self):
        if self.category and self.category.user_id != self.user_id:
            raise ValidationError({
                'category': 'Это категория другого пользователя',
            })

    @property
    def week(self):
        local_time = timezone.localtime(self.created_at)
        return local_time.isocalendar().week

    week.fget.short_description = 'Неделя'
