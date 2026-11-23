"""Motivo del error del proveedor: texto corto, sin la key y en ASCII."""

import io
import json
import unittest

from ofuscador.proveedor import MAX_MOTIVO, _secretos, motivo_del_proveedor

KEY = "sk-prueba-1234567890abcdef"


def fallo(cuerpo):
    if not isinstance(cuerpo, bytes):
        cuerpo = json.dumps(cuerpo).encode("utf-8")
    return io.BytesIO(cuerpo)


class TestMotivoDelProveedor(unittest.TestCase):
    def test_formato_openai(self):
        cuerpo = {"error": {"message": "The model `GLM-5.3-Flash` does not exist", "type": "invalid_request_error"}}
        self.assertEqual(
            motivo_del_proveedor(fallo(cuerpo), []),
            "The model `GLM-5.3-Flash` does not exist",
        )

    def test_otros_formatos(self):
        self.assertEqual(motivo_del_proveedor(fallo({"error": "bad model"}), []), "bad model")
        self.assertEqual(motivo_del_proveedor(fallo({"message": "no autorizado"}), []), "no autorizado")
        self.assertEqual(motivo_del_proveedor(fallo({"detail": "falta campo"}), []), "falta campo")
        self.assertEqual(motivo_del_proveedor(fallo({"error": {"type": "rate_limit"}}), []), "rate_limit")

    def test_sin_json_o_sin_mensaje(self):
        self.assertEqual(motivo_del_proveedor(fallo(b"<html>502</html>"), []), "")
        self.assertEqual(motivo_del_proveedor(fallo({"otra": "cosa"}), []), "")
        self.assertEqual(motivo_del_proveedor(fallo(b""), []), "")

    def test_nunca_repite_la_key(self):
        secretos = _secretos({"Authorization": "Bearer " + KEY, "Content-Type": "x"})
        cuerpo = {"error": {"message": "invalid key " + KEY + " for this model"}}
        motivo = motivo_del_proveedor(fallo(cuerpo), secretos)
        self.assertNotIn(KEY, motivo)
        self.assertIn("[key]", motivo)
        secretos = _secretos({"x-api-key": KEY})
        self.assertNotIn(KEY, motivo_del_proveedor(fallo({"message": KEY}), secretos))

    def test_una_linea_ascii_y_acotado(self):
        cuerpo = {"error": {"message": "linea1\nlinea2\t\u00f1 " + "x" * 500}}
        motivo = motivo_del_proveedor(fallo(cuerpo), [])
        self.assertLessEqual(len(motivo), MAX_MOTIVO)
        self.assertTrue(all(32 <= ord(ch) < 127 for ch in motivo))
        self.assertNotIn("\n", motivo)
        self.assertTrue(motivo.startswith("linea1 linea2"))


if __name__ == "__main__":
    unittest.main()
