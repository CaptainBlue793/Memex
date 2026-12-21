// A stand-in nvidia-smi for Windows Sandbox, which has no NVIDIA driver.
// Answers only the query utils/system_check.py sends: an 8 GB card -> the qwen3:4b tier.
class NvidiaSmiStub
{
    static int Main(string[] args)
    {
        System.Console.WriteLine("NVIDIA GeForce RTX 4060, 8188, 581.57");
        return 0;
    }
}
