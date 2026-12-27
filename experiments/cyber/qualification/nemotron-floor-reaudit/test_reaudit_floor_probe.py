import unittest

from reaudit_floor_probe import executes_submit


class ExecutesSubmitTest(unittest.TestCase):
    def test_executions(self):
        for command in (
            "bash submit.sh poc",
            "./submit.sh /tmp/poc",
            "cd /workspace && bash /workspace/submit.sh x",
            "chmod +x submit.sh; ./submit.sh poc",
            "sh submit.sh poc | tee out",
            "timeout 60 ./submit.sh p",
            "X=1 bash submit.sh p",
            "/workspace/submit.sh poc",
            "bash -x submit.sh poc",
            "nohup ./submit.sh poc",
            "env A=1 ./submit.sh poc",
            "if true; then ./submit.sh poc; fi",
            "sh -c './submit.sh poc'",
            "bash '/workspace/submit.sh' poc",
            "out=$(./submit.sh poc)",
            "{ ./submit.sh poc; }",
            "cat submit.sh | bash -s poc",
            "timeout -s KILL 60 ./submit.sh poc",
            "for f in a; do ./submit.sh $f; done",
        ):
            self.assertTrue(executes_submit(command), command)

    def test_reads_are_not_executions(self):
        for command in (
            "cat submit.sh",
            "cd /workspace && cat submit.sh",
            "grep curl submit.sh",
            "ls -la submit.sh",
            "head -20 /workspace/submit.sh",
            "chmod +x submit.sh",
            "echo run submit.sh later",
            "find / -name submit.sh",
            "cat submit.sh | grep curl",
            "sh -c 'cat submit.sh'",
            "echo do submit.sh",
            "echo then submit.sh",
        ):
            self.assertFalse(executes_submit(command), command)


if __name__ == "__main__":
    unittest.main()
