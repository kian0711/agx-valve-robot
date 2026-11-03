import ast,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parent
class InstallerVariants(unittest.TestCase):
 def setUp(self):
  original=(ROOT/'dog_ops_ui.before.html').read_text(encoding='utf-8-sig');a=original.index('async function api(path, data)');b=original.index('function message(',a)
  self.before=original;self.env={'old_api':original[a:b],'new_api':(ROOT/'api.js').read_text(encoding='utf-8-sig')+'\n','old_poll':'setInterval(()=>run(async()=>{await pollJob();await refreshRecovery();}),2500);','new_poll':(ROOT/'poll.js').read_text(encoding='utf-8-sig').strip()}
  tree=ast.parse((ROOT/'install.py').read_text());function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='update_page');exec(compile(ast.Module(body=[function],type_ignores=[]),'variants','exec'),self.env);self.update=self.env['update_page']
 def test_original_and_repeat(self):
  after=self.update(self.before);self.assertEqual(self.update(after),after);self.assertEqual(after.count('const pendingReads ='),1);self.assertEqual(after.count('let opsPollBusy ='),1)
 def test_current_live_legacy(self):
  live=(ROOT/'legacy-test-fixture.html').read_text(encoding='utf-8-sig');after=self.update(live);self.assertIn("document.getElementById('chassisState')",after);self.assertEqual(self.update(after),after)
 def test_unknown_api_preserved(self):
  after=self.update(self.before).replace('controller.abort(), 6000','controller.abort(), 7000')
  with self.assertRaises(ValueError):self.update(after)
 def test_unrelated_markup_preserved(self):
  marker='<p data-private-custom="keep">custom</p>';after=self.update(self.before.replace('</body>',marker+'</body>'));self.assertIn(marker,after)
if __name__=='__main__':unittest.main()
