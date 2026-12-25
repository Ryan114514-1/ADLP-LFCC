using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

class AdlpLfccLauncher
{
    [STAThread]
    static int Main(string[] args)
    {
        string here = AppDomain.CurrentDomain.BaseDirectory;
        string script = Path.Combine(here, "run_adlp_lfcc.pyw");
        if (!File.Exists(script))
        {
            MessageBox.Show("run_adlp_lfcc.pyw was not found next to this launcher.", "ADLP-LFCC");
            return 1;
        }
        try
        {
            var psi = new ProcessStartInfo(FindPythonw(), "\"" + script + "\"");
            psi.WorkingDirectory = here;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            Process.Start(psi);
            return 0;
        }
        catch (Exception ex)
        {
            MessageBox.Show("Could not start ADLP-LFCC: " + ex.Message + "\n\nInstall Python 3.11+ (python.org) and tick Add Python to PATH, then run: pip install -r requirements.txt", "ADLP-LFCC");
            return 1;
        }
    }

    static string FindPythonw()
    {
        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        string pf = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
        string[] roots = new string[] { Path.Combine(local, "Programs", "Python"), Path.Combine(pf, "Python") };
        foreach (string root in roots)
        {
            if (!Directory.Exists(root)) continue;
            string[] dirs = Directory.GetDirectories(root);
            Array.Sort(dirs);
            Array.Reverse(dirs);
            foreach (string d in dirs)
            {
                string candidate = Path.Combine(d, "pythonw.exe");
                if (File.Exists(candidate)) return candidate;
            }
        }
        return "pythonw.exe";
    }
}
