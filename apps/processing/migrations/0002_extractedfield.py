from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("processing", "0001_initial")]

    operations = [
        migrations.CreateModel(
            name="ExtractedField",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(choices=[("invoice_number", "Invoice number"), ("customer_name", "Customer name"), ("invoice_date", "Invoice date"), ("total_amount", "Total amount")], max_length=40)),
                ("value", models.TextField(blank=True)),
                ("normalized_value", models.TextField(blank=True)),
                ("confidence", models.DecimalField(decimal_places=3, default=0, max_digits=4)),
                ("state", models.CharField(choices=[("ok", "OK"), ("low_confidence", "Low confidence"), ("missing", "Missing"), ("malformed", "Malformed"), ("duplicate", "Duplicate")], default="missing", max_length=20)),
                ("source", models.CharField(blank=True, max_length=80)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("job", models.ForeignKey(on_delete=models.deletion.CASCADE, related_name="extracted_fields", to="processing.processingjob")),
            ],
            options={"ordering": ["id"]},
        ),
        migrations.AddConstraint(model_name="extractedfield", constraint=models.UniqueConstraint(fields=("job", "name"), name="uniq_extracted_field_per_job")),
    ]
