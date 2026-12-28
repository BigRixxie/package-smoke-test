// Sample program for the tests of Package Smoke Test. Needs its data file to convert.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Threading;

static class Demo
{
    static int Main(string[] args)
    {
        string home = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
        string data = Path.Combine(home, "data", "header.txt");
        switch (args.Length > 0 ? args[0] : "")
        {
            case "--version":
#if WRONG_VERSION
                Console.WriteLine("demo 9.9.9");
#else
                Console.WriteLine("demo 1.2.3");
#endif
                return 0;
            case "--help":
                Console.WriteLine("usage: demo convert INPUT OUTPUT");
#if BAD_EXIT
                return 3;
#else
                return 0;
#endif
            case "convert":
                if (!File.Exists(data))
                {
                    Console.Error.WriteLine("demo: cannot open " + data);
                    return 1;
                }
                File.WriteAllText(args[2], File.ReadAllText(data) + File.ReadAllText(args[1]));
                return 0;
            case "settings":
                string dir = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "PstDemo");
                Directory.CreateDirectory(dir);
                File.WriteAllText(Path.Combine(dir, "settings"), "x");
                return 0;
            case "hang":
                Console.WriteLine("started");
                Thread.Sleep(600000);
                return 0;
            case "background":
                var info = new ProcessStartInfo(Assembly.GetExecutingAssembly().Location, "hang");
                info.UseShellExecute = false;
                Process.Start(info);
                return 0;
            case "env":
                foreach (System.Collections.DictionaryEntry v in Environment.GetEnvironmentVariables())
                    Console.WriteLine(v.Key + "=" + v.Value);
                return 0;
        }
        Console.Error.WriteLine("demo: unknown command");
        return 2;
    }
}
