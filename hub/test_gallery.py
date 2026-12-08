"""Tests for hub/gallery.py (the Images window): listing, where each image was sent, and deleting.
Run: python3 hub/test_gallery.py"""
import json
import os
import tempfile
import unittest

import gallery
import site_config

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


class GalleryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.saved = (gallery.HERE, gallery.LAB, gallery.LIT, gallery.UPLOADS)
        gallery.HERE = root
        gallery.LAB = os.path.join(root, "hub", "lab")
        gallery.LIT = os.path.join(root, "hub", "literature")
        gallery.UPLOADS = os.path.join(gallery.LAB, "uploads")
        self.sent = self.image("fock/thread-a/20261203-101010-aaaaaa.png")
        self.waiting = self.image("hartree/L002/20261204-090000-bbbbbb.png")
        self.unused = self.image("lab/general/20261204-120000-cccccc.png")
        self.write("hub/lab/fock/threads/thread-a.json", {"slug": "thread-a", "title": "Hopping integrals", "status": "idle",
                   "messages": [{"who": site_config.OWNER, "text": "look\n[image: {}]".format(self.sent)}], "pending": []})
        msg = "this one [image: {}]".format(self.waiting)
        self.write("hub/literature/L002-some-list/thread.json", {"status": "queued", "messages": [{"who": site_config.OWNER, "text": msg}],
                   "pending": [{"kind": "message", "text": msg}]})
        self.write("hub/literature/L002-some-list/list.json", {"title": "BaTiO3 phases"})

    def tearDown(self):
        gallery.HERE, gallery.LAB, gallery.LIT, gallery.UPLOADS = self.saved
        self.tmp.cleanup()

    def image(self, rel):
        full = os.path.join(self.tmp.name, "hub", "lab", "uploads", rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as f:
            f.write(PNG)
        return "hub/lab/uploads/" + rel

    def write(self, rel, data):
        full = os.path.join(self.tmp.name, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            json.dump(data, f)

    def test_lists_newest_first_with_uses(self):
        imgs = gallery.images()
        self.assertEqual([i["path"] for i in imgs], [self.unused, self.waiting, self.sent])
        by = {i["path"]: i for i in imgs}
        self.assertEqual(by[self.unused]["uses"], [])
        self.assertEqual(by[self.sent]["uses"], [{"where": "Fock · Hopping integrals", "fock": "thread-a", "busy": False}])
        self.assertEqual(by[self.waiting]["uses"][0]["hartree"], "L002")
        self.assertTrue(by[self.waiting]["uses"][0]["busy"])
        self.assertEqual(by[self.sent]["when"], "2026-12-03T10:10:10")

    def test_lab_master_discussion_counts(self):
        self.write("hub/lab/discuss/project-demo-phases.json", {"messages": [{"who": site_config.OWNER, "text": "[image: {}]".format(self.unused)}]})
        use = gallery.uses()[self.unused][0]
        self.assertEqual(use["where"], "Lab master · project demo-phases")
        self.assertFalse(use["busy"])

    def test_delete_removes_file_and_empty_folders(self):
        self.assertEqual(gallery.delete([self.unused]), "Deleted 1 file.")
        self.assertFalse(os.path.exists(os.path.join(gallery.UPLOADS, "lab")))
        self.assertTrue(os.path.isdir(gallery.UPLOADS))
        self.assertEqual(gallery.delete([self.sent]), "Deleted 1 file.")
        self.assertEqual(len(gallery.images()), 1)

    def test_refuses_unanswered(self):
        with self.assertRaisesRegex(gallery.GalleryError, "hasn't been answered"):
            gallery.delete([self.unused, self.waiting])
        self.assertEqual(len(gallery.images()), 3)                 # nothing deleted: it's all or none

    def test_pdfs_count(self):
        pdf = os.path.join(gallery.UPLOADS, "hartree", "L002", "20261204-130000-eeeeee.pdf")
        with open(pdf, "wb") as f:
            f.write(b"%PDF-1.7 test")
        self.write("hub/lab/discuss/PRD001-x.json", {"messages": [{"who": site_config.OWNER, "text": "[pdf: hub/lab/uploads/hartree/L002/20261204-130000-eeeeee.pdf]"}]})
        top = gallery.images()[0]
        self.assertEqual((top["kind"], top["uses"][0]["where"]), ("pdf", "Lab master · PRD001"))
        self.assertEqual(gallery.delete([top["path"]]), "Deleted 1 file.")

    def test_refuses_other_files(self):
        for bad in ("hub/lab/board.json", "hub/lab/uploads/../board.png", "/etc/hosts", "hub/lab/uploads/fock/x.txt", ""):
            with self.assertRaises(gallery.GalleryError, msg=bad):
                gallery.delete([bad])
        with self.assertRaisesRegex(gallery.GalleryError, "already gone"):
            gallery.delete(["hub/lab/uploads/fock/none/20261204-000000-dddddd.png"])
        with self.assertRaisesRegex(gallery.GalleryError, "Pick"):
            gallery.delete([])


if __name__ == "__main__":
    unittest.main()
