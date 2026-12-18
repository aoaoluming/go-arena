import unittest,tempfile
import cli
from pathlib import Path

class Go(unittest.TestCase):
    def test_ko(self):
        g=cli.new(9)
        for p in 'A2 B2 B1 A3 C2 C3 H9 B4 B3'.split():
            cli.move(g,g['turn'],p)
        self.assertEqual(g['captures']['B'],1)
        with self.assertRaisesRegex(ValueError,'superko'):
            cli.move(g,'W','B2')
        with self.assertRaisesRegex(ValueError,'occupied'):
            cli.move(g,'W','B3')
        with self.assertRaisesRegex(ValueError,'suicide'):
            cli.move(g,'W','A1')

    def test_finish(self):
        g=cli.new()
        cli.move(g,'B','Q16')
        cli.move(g,'W','pass')
        cli.move(g,'B','pass')
        self.assertIn(';B[pd];W[];B[]',cli.sgf(g))
        self.assertEqual(g['result'],'B+353.5')
        with self.assertRaises(ValueError):
            cli.move(g,'W','D4')

    def test_update(self):
        old=cli.DB
        with tempfile.TemporaryDirectory() as tmp:
            cli.DB=Path(tmp)/'test.db'
            try:
                g=cli.save(cli.new())
                stale=cli.load(g['id'])
                cli.save(cli.move(g,'B','D4'),0)
                with self.assertRaises(ValueError):
                    cli.save(cli.move(stale,'B','Q16'),0)
                cli.move(g,'W','RESIGN')
                self.assertEqual(g['result'],'B+R')
            finally:
                cli.DB=old

if __name__=='__main__':
    unittest.main()
