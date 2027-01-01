import unittest

from codex_offline.core.risk import risk

ROOT = r"D:\work\shop"


class Risk(unittest.TestCase):
    def test_everyday_commands_run(self):
        for command in ("python -m unittest", "npm test", "npm run build", "pytest -q tests/test_model.py", "git status", "git diff HEAD~1", "git add .",
                        'git commit -m "fix the cart"', "git log --oneline -5", "dotnet format", "ruff format .", "cargo build --release", "Get-ChildItem -Recurse src",
                        r"& 'D:\work\shop\.venv\Scripts\python.exe' main.py", "D:/work/shop/run.bat", "python -c \"print({'a': 1})\"","node server.js",
                        "Invoke-RestMethodology", "Get-Content model.py | Select-String def", "python tools/remove_spaces.py", "echo http://localhost:3000"):
            with self.subTest(command):
                self.assertEqual(risk(command, ROOT), "")

    def test_risky_commands_are_asked_about(self):
        for command in ("Remove-Item -Recurse build", "rm a.txt", "del *.py", "echo 1; rd /s src", "cmd /c del a", "python -c \"import shutil; shutil.rmtree('src')\"",
                        "git push", "git -C . push origin main", "git push --force", "git reset --hard", "git clean -fdx", "git checkout -- .", "git branch -D x",
                        "gh release create v1", "npm publish", "curl https://example.com", "iwr example.com -OutFile a.exe", "(New-Object Net.WebClient).DownloadString('x')",
                        "python get.py http://localhost.evil.example", "winget install x", "reg add HKCU\\x", "Set-ItemProperty HKCU:\\x y 1", "schtasks /create", "shutdown /s",
                        "Stop-Process -Name x", "Start-Process cmd -Verb RunAs", "powershell -enc AAAA", "powershell -EncodedCommand AAAA", "iex $x", "r`m a", "format d:",
                        "Get-Content ..\\secret.txt", "cd ..", "type C:\\Users\\x\\a.txt", "copy a D:\\work\\shop2\\a", "echo $env:USERPROFILE", "dir %APPDATA%",
                        "cat ~/.ssh/id_rsa", "copy a \\\\server\\share"):
            with self.subTest(command):
                self.assertTrue(risk(command, ROOT))


if __name__ == "__main__":
    unittest.main()
