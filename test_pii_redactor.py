"""Unit tests for pii_redactor.redact_text (Python built-in unittest only)."""

import unittest

from pii_redactor import (
    EMAIL_PLACEHOLDER,
    ID_PLACEHOLDER,
    PHONE_PLACEHOLDER,
    redact_text,
)

ZERO_COUNTS = {"email": 0, "phone": 0, "cpf": 0, "cnpj": 0, "ssn": 0}


class TestEmailRedaction(unittest.TestCase):
    def test_single_email_is_masked(self):
        text = "Favor responder para maria.silva@empresa.com.br hoje."
        redacted, counts = redact_text(text)
        self.assertEqual(redacted, f"Favor responder para {EMAIL_PLACEHOLDER} hoje.")
        self.assertEqual(counts["email"], 1)

    def test_multiple_emails_are_masked(self):
        text = "To: john.doe@example.com; Cc: finance+rj@corp-x.com"
        redacted, counts = redact_text(text)
        self.assertNotIn("john.doe@example.com", redacted)
        self.assertNotIn("finance+rj@corp-x.com", redacted)
        self.assertEqual(redacted.count(EMAIL_PLACEHOLDER), 2)
        self.assertEqual(counts["email"], 2)


class TestIdDocumentRedaction(unittest.TestCase):
    def test_formatted_cpf_is_masked_as_id(self):
        text = "CPF do titular: 123.456.789-09 (documento principal)."
        redacted, counts = redact_text(text)
        self.assertEqual(
            redacted,
            f"CPF do titular: {ID_PLACEHOLDER} (documento principal).",
        )
        self.assertEqual(counts["cpf"], 1)
        self.assertEqual(counts["cnpj"], 0)

    def test_bare_cnpj_and_cpf_are_masked_as_id(self):
        redacted, counts = redact_text("CNPJ: 12345678000195 e CPF: 12345678909.")
        self.assertNotIn("12345678000195", redacted)
        self.assertNotIn("12345678909", redacted)
        self.assertEqual(redacted.count(ID_PLACEHOLDER), 2)
        self.assertEqual(counts["cnpj"], 1)
        self.assertEqual(counts["cpf"], 1)

    def test_cnpj_formatted_is_masked_as_id(self):
        text = "CNPJ da contratada: 12.345.678/0001-95, inscricao ativa."
        redacted, counts = redact_text(text)
        self.assertEqual(
            redacted,
            f"CNPJ da contratada: {ID_PLACEHOLDER}, inscricao ativa.",
        )
        self.assertEqual(counts["cnpj"], 1)

    def test_us_ssn_is_masked_as_id(self):
        text = "US taxpayer SSN: 123-45-6789."
        redacted, counts = redact_text(text)
        self.assertEqual(redacted, f"US taxpayer SSN: {ID_PLACEHOLDER}.")
        self.assertEqual(counts["ssn"], 1)
        self.assertEqual(counts["phone"], 0)


class TestPhoneRedaction(unittest.TestCase):
    def test_common_phone_formats_are_masked(self):
        samples = [
            "+55 11 91234-5678",
            "(11) 91234-5678",
            "+1 (555) 123-4567",
            "555-123-4567",
            "555.123.4567",
            "0800 123 4567",
        ]
        for sample in samples:
            with self.subTest(sample=sample):
                redacted, counts = redact_text(f"Ligue para {sample}.")
                self.assertEqual(redacted, f"Ligue para {PHONE_PLACEHOLDER}.")
                self.assertEqual(counts["phone"], 1)

    def test_iso_dates_and_prices_are_not_masked_as_phone(self):
        text = "Vencimento 2024-01-15, valor R$ 48.500,00, clausula 4.2."
        redacted, counts = redact_text(text)
        self.assertEqual(redacted, text)
        self.assertEqual(counts["phone"], 0)


class TestCleanText(unittest.TestCase):
    def test_text_without_pii_is_unchanged(self):
        text = (
            "CONTRATO DE PRESTACAO DE SERVICOS\n"
            "O prestador devera entregar o relatorio final em 30 dias.\n"
            "Vigencia de 24 meses."
        )
        redacted, counts = redact_text(text)
        self.assertEqual(redacted, text)
        self.assertEqual(counts, ZERO_COUNTS)

    def test_empty_string_is_unchanged_with_zero_counts(self):
        redacted, counts = redact_text("")
        self.assertEqual(redacted, "")
        self.assertEqual(counts, ZERO_COUNTS)


class TestMixedDocument(unittest.TestCase):
    def test_all_categories_in_one_document(self):
        document = (
            "Cliente: Maria Silva, CPF 123.456.789-09, "
            "CNPJ 12.345.678/0001-95. Contato: maria.silva@empresa.com.br, "
            "tel +55 11 91234-5678. US contact: SSN 123-45-6789, "
            "phone +1 (555) 123-4567."
        )
        redacted, counts = redact_text(document)
        for secret in (
            "123.456.789-09",
            "12.345.678/0001-95",
            "maria.silva@empresa.com.br",
            "91234-5678",
            "123-45-6789",
            "123-4567",
        ):
            self.assertNotIn(secret, redacted)
        self.assertEqual(redacted.count(EMAIL_PLACEHOLDER), 1)
        self.assertEqual(redacted.count(ID_PLACEHOLDER), 3)
        self.assertEqual(redacted.count(PHONE_PLACEHOLDER), 2)
        self.assertEqual(
            counts, {"email": 1, "phone": 2, "cpf": 1, "cnpj": 1, "ssn": 1}
        )

    def test_counts_schema_always_present(self):
        _, counts = redact_text("texto simples")
        self.assertEqual(counts, ZERO_COUNTS)


class TestContract(unittest.TestCase):
    def test_redaction_is_idempotent(self):
        document = "CPF 123.456.789-09, email joao@x.com, tel (11) 91234-5678."
        once, counts_once = redact_text(document)
        twice, counts_twice = redact_text(once)
        self.assertEqual(once, twice)
        self.assertEqual(counts_twice, ZERO_COUNTS)

    def test_non_string_input_raises_type_error(self):
        with self.assertRaises(TypeError):
            redact_text(None)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()