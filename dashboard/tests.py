from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse


class DashboardTests(TestCase):
    host = "127.0.0.1"

    def request(self, method, url, **kwargs):
        kwargs.setdefault("HTTP_HOST", self.host)
        return getattr(self.client, method)(url, **kwargs)

    def test_home_page_loads(self):
        response = self.request("get", reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Upload Business Dataset")

    def test_unsupported_file_type_is_rejected(self):
        upload = SimpleUploadedFile(
            "notes.txt",
            b"not a supported dataset",
            content_type="text/plain",
        )

        response = self.request(
            "post",
            reverse("home"),
            data={"file": upload},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please upload a CSV or Excel file.")

    @override_settings(MAX_DATASET_UPLOAD_SIZE=4)
    def test_oversized_upload_is_rejected(self):
        upload = SimpleUploadedFile(
            "data.csv",
            b"name,sales\nWidget,100\n",
            content_type="text/csv",
        )

        response = self.request(
            "post",
            reverse("home"),
            data={"file": upload},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "uploaded file is too large")

    def test_ask_data_requires_a_dataset(self):
        response = self.request(
            "post",
            reverse("ask_data"),
            data=b'{"question":"What are total sales?"}',
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content,
            {"error": "Please upload a dataset first."},
        )
