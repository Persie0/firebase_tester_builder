"""Both debug APK entry points must run the app-owned generator before Flutter."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
WORKFLOWS={
    "debug_create_app.yml": (
        "steps.target.outputs.owner == 'Persie0'",
        "steps.target.outputs.app == 'biblestories'",
    ),
    "debug_build_release_reusable.yml": ("github.repository == 'Persie0/biblestories'",),
}
NODE="Setup Node for Little Bible Flutter"
PREP="Prepare Little Bible Flutter content"


def steps(path):
    source=(ROOT/".github/workflows"/path).read_text()
    positions=list(re.finditer(r"^      - name: ([^\n]+)$", source, re.M))
    return {
        match.group(1): source[match.start():positions[i+1].start() if i+1<len(positions) else len(source)]
        for i,match in enumerate(positions)
    }


def shell(step):
    return re.search(r"^        run: \|\n((?:^          .*\n)+)",step,re.M).group(1)


class LittleBiblePreparationTest(unittest.TestCase):
    def test_scoped_node_setup_precedes_mandatory_preparation_and_flutter(self):
        for workflow, scope in WORKFLOWS.items():
            with self.subTest(workflow=workflow):
                s=steps(workflow)
                for name in (NODE,PREP):
                    self.assertIn("steps.project.outputs.type == 'flutter'",s[name])
                    for match in scope:
                        self.assertIn(match,s[name])
                self.assertIn("uses: actions/setup-node@v6",s[NODE])
                self.assertIn("node-version: '24'",s[NODE])
                self.assertIn("package-manager-cache: false",s[NODE])
                self.assertNotIn("continue-on-error",s[PREP])
                self.assertLess(list(s).index(NODE),list(s).index(PREP))
                self.assertLess(list(s).index(PREP),list(s).index("Build Flutter debug APK"))
                if "Run Flutter tests" in s:
                    self.assertLess(list(s).index(PREP),list(s).index("Run Flutter tests"))
                self.assertIn('cd "$PROJECT_ROOT"',shell(s[PREP]))
                self.assertIn("node prepare.mjs",shell(s[PREP]))

    @unittest.skipUnless(shutil.which("node"),"Node is required for entry-point execution")
    def test_exact_workflow_shell_uses_target_root_and_fails_closed(self):
        for workflow in WORKFLOWS:
            with self.subTest(workflow=workflow), tempfile.TemporaryDirectory() as tmp:
                workspace=Path(tmp)
                app=workspace/"selected app"
                app.mkdir()
                # Deliberately minimal test-only generated artifacts.
                generator=app/"prepare.mjs"
                generator.write_text(
                    "import fs from 'node:fs';"
                    "for(const d of ['lib','sealed','content'])fs.mkdirSync(d,{recursive:true});"
                    "for(const f of ['lib/animation_key.dart','sealed/stage.html.bin',"
                    "'sealed/canvas.html.bin','content/stories.json'])fs.writeFileSync(f,'fixture');"
                )
                env={**os.environ,"PROJECT_ROOT":str(app)}
                body=shell(steps(workflow)[PREP])
                result=subprocess.run(["bash","-c",body],cwd=workspace,env=env,capture_output=True)
                self.assertEqual(result.returncode,0,result.stderr.decode())
                self.assertFalse((workspace/"sealed").exists())
                for rel in ("lib/animation_key.dart","sealed/stage.html.bin","sealed/canvas.html.bin","content/stories.json"):
                    self.assertTrue((app/rel).is_file())
                # A failing generator must not pass even if stale outputs exist.
                generator.write_text("process.exit(7);")
                result=subprocess.run(["bash","-c",body],cwd=workspace,env=env,capture_output=True)
                self.assertEqual(result.returncode,7)
                # A successful but incomplete generator also fails.
                (app/"sealed/canvas.html.bin").unlink()
                generator.write_text("process.exit(0);")
                result=subprocess.run(["bash","-c",body],cwd=workspace,env=env,capture_output=True)
                self.assertNotEqual(result.returncode,0)
                generator.unlink()
                result=subprocess.run(["bash","-c",body],cwd=workspace,env=env,capture_output=True)
                self.assertNotEqual(result.returncode,0)


if __name__=="__main__":
    unittest.main()
