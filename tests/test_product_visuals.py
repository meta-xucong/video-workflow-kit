import unittest

from product_video.visuals import bind_manifest


class VisualTests(unittest.TestCase):
    def test_generated_alias_is_not_proof(self):
        shot = dict(id="s1", visuals=["image", "alias"], proof_visuals=["alias"])
        image = dict(path="generated.png", sha256="a", kind="illustration")
        assets = dict(image=image, alias=dict(path="alias.png", sha256="a", kind="product_photo"))
        row = dict(image, shots=["s1"], source="generated")
        with self.assertRaisesRegex(ValueError, "cannot be used as product proof"):
            bind_manifest(dict(assets=assets, shots=[shot]), {"image": row})

    def test_preparer_must_use_selected_visual_and_shot(self):
        image = dict(path="selected.png", sha256="a", kind="graphic")
        shots = [dict(id="s1", visuals=["image"], proof_visuals=[])]
        project = dict(assets={"image": image}, shots=shots)
        row = dict(image, shots=["s1"], source="existing")
        bind_manifest(project, {"image": row})
        with self.assertRaisesRegex(ValueError, "did not consume planned visual"):
            bind_manifest(project, {"image": dict(row, sha256="changed")})
        with self.assertRaisesRegex(ValueError, "did not consume visual"):
            bind_manifest(project, {"image": dict(row, shots=["s2"])})
