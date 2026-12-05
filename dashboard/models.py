from django.db import models


class DatasetAnalysis(models.Model):

    file_name = models.CharField(max_length=255)

    total_rows = models.PositiveIntegerField(default=0)

    total_columns = models.PositiveIntegerField(default=0)

    total_sales = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True
    )

    total_profit = models.DecimalField(
        max_digits=15,
        decimal_places=2,
        null=True,
        blank=True
    )

    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.file_name