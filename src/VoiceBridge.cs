// x64, .NET Framework. Standard output carries raw 16 kHz mono PCM, input is
// UTF-8 text. Process loopback excludes this process and its speech renderer.
using System;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Speech.Synthesis;
using System.Threading;
using System.Text;
using System.Diagnostics;
using System.Collections.Generic;
using System.Media;

// Use the installed desktop voice where possible. Otherwise render with an
// offline, local eSpeak NG library. Keep playback in this process so the
// original loopback exclusion applies to both renderers.
sealed class LocalVoice {
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    delegate int Sink(IntPtr data,int samples,IntPtr events);
    [DllImport("espeak-ng.dll", CallingConvention=CallingConvention.Cdecl)]
    static extern int espeak_Initialize(int mode,int length,byte[] path,int options);
    [DllImport("espeak-ng.dll", CallingConvention=CallingConvention.Cdecl)]
    static extern int espeak_SetVoiceByName(string name);
    [DllImport("espeak-ng.dll", CallingConvention=CallingConvention.Cdecl)]
    static extern void espeak_SetSynthCallback(Sink callback);
    [DllImport("espeak-ng.dll", CallingConvention=CallingConvention.Cdecl)]
    static extern int espeak_Synth(byte[] text,UIntPtr size,uint position,int unit,uint end,uint flags,IntPtr id,IntPtr data);
    readonly int frequency;
    readonly Sink sink;
    MemoryStream pcm;
    public LocalVoice(string code) {
        // Synchronous synthesis. 0x8000 prevents a library exit on missing data.
        string folder=AppDomain.CurrentDomain.BaseDirectory;
        if(!File.Exists(Path.Combine(folder,"espeak-ng.dll")) ||
           !File.Exists(Path.Combine(folder,"espeak-ng-data","phondata")))
            throw new FileNotFoundException("Missing local speech data");
        // Windows builds of the library use narrow fopen paths. A relative
        // data path keeps this helper portable under non-ASCII user folders.
        Directory.SetCurrentDirectory(folder);
        frequency=espeak_Initialize(2,0,new byte[]{46,0},0x8000);
        if(frequency<=0 || espeak_SetVoiceByName(code=="zh"?"cmn":code)!=0)
            throw new InvalidOperationException("Speech language unavailable");
        sink=Collect;
        espeak_SetSynthCallback(sink);
    }
    int Collect(IntPtr ptr,int count,IntPtr events) {
        if(count>0 && ptr!=IntPtr.Zero) {
            var data=new byte[count*2];
            Marshal.Copy(ptr,data,0,data.Length);
            pcm.Write(data,0,data.Length);
        }
        return 0;
    }
    public byte[] Render(string text) {
        var utf8=Encoding.UTF8.GetBytes(text+"\0");
        using(pcm=new MemoryStream()) {
            if(espeak_Synth(utf8,(UIntPtr)utf8.Length,0,1,0,1,IntPtr.Zero,IntPtr.Zero)!=0 || pcm.Length==0)
                throw new InvalidOperationException("No audio rendered");
            using(var writer=new BinaryWriter(new MemoryStream())) {
                writer.Write(Encoding.ASCII.GetBytes("RIFF"));
                writer.Write((int)pcm.Length+36);
                writer.Write(Encoding.ASCII.GetBytes("WAVEfmt "));
                writer.Write(16); writer.Write((short)1); writer.Write((short)1);
                writer.Write(frequency); writer.Write(frequency*2);
                writer.Write((short)2); writer.Write((short)16);
                writer.Write(Encoding.ASCII.GetBytes("data")); writer.Write((int)pcm.Length);
                pcm.WriteTo(writer.BaseStream);
                return ((MemoryStream)writer.BaseStream).ToArray();
            }
        }
    }
}

[ComImport, Guid("72A22D78-CDE4-431D-B8CC-843A71199B6D"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IOperation {
    void GetActivateResult(out int hr,[MarshalAs(UnmanagedType.IUnknown)] out object obj);
}
[Guid("41D949AB-9862-444A-80F6-C261334DA5EB"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IDone {
    [PreserveSig] int ActivateCompleted(IOperation op);
}
[ComImport, Guid("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IClient {
    void Initialize(int shared, uint flags, long duration, long periodic, ref Wave wave, IntPtr session);
    void GetBufferSize(out uint frames);
    void GetStreamLatency(out long latency);
    void GetCurrentPadding(out int n);
    void IsFormatSupported(int shared, IntPtr wave, IntPtr closest);
    void GetMixFormat(out IntPtr wave);
    void GetDevicePeriod(out long a,out long b);
    void Start();
    void Stop();
    void Reset();
    void SetEventHandle(IntPtr ev);
    void GetService(ref Guid iid,[MarshalAs(UnmanagedType.IUnknown)] out object result);
}
[ComImport, Guid("C8ADBD64-E71E-48A0-A4DE-185C395CD317"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IReader {
    [PreserveSig] int GetBuffer(out IntPtr data,out uint frames,out uint flags,IntPtr pos,IntPtr clock);
    void ReleaseBuffer(uint frames);
    void GetNextPacketSize(out uint frames);
}
[StructLayout(LayoutKind.Sequential,Pack=2)]
public struct Wave {
    public ushort type, channels;
    public uint rate, bytes;
    public ushort block, bits, extra;
}
[StructLayout(LayoutKind.Explicit, Size=24)]
public struct Variant {
    [FieldOffset(0)] public ushort vt;
    [FieldOffset(8)] public int size;
    [FieldOffset(16)] public IntPtr blob;
}
[ComVisible(true), Guid("94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IAgileObject {}
[ComVisible(true), ClassInterface(ClassInterfaceType.None)]
public class Ready:IDone,IAgileObject {
    public ManualResetEvent complete = new ManualResetEvent(false);
    public IClient audio;
    public Exception failure;
    public int ActivateCompleted(IOperation op) {
        try {
            object obj; int hr;
            op.GetActivateResult(out hr,out obj);
            Marshal.ThrowExceptionForHR(hr);
            audio=(IClient)obj;
        } catch (Exception ex) { failure=ex; }
        finally { complete.Set(); }
        return 0;
    }
}
class VoiceBridge {
    [DllImport("Mmdevapi.dll",ExactSpelling=true,CharSet=CharSet.Unicode)]
    static extern int ActivateAudioInterfaceAsync(string path,ref Guid id,ref Variant activation,
             [MarshalAs(UnmanagedType.Interface)] IDone cb, out IOperation op);
    static IClient Open() {
        Ready r=new Ready();
        int[] args = {1,Process.GetCurrentProcess().Id,1};
        GCHandle pin=GCHandle.Alloc(args,GCHandleType.Pinned);
        try {
            Variant v=new Variant{vt=65,size=12,blob=pin.AddrOfPinnedObject()};
            IOperation op; Guid id=typeof(IClient).GUID;
            Marshal.ThrowExceptionForHR(ActivateAudioInterfaceAsync(@"VAD\Process_Loopback",ref id,ref v,r,out op));
            if(!r.complete.WaitOne(6000)) throw new TimeoutException();
            GC.KeepAlive(op);
            if(r.failure!=null) throw r.failure;
            Wave w=new Wave{type=1,channels=1,rate=16000,bytes=32000,block=2,bits=16};
            r.audio.Initialize(0,0x80060000,0,0,ref w,IntPtr.Zero);
            return r.audio;
        } finally { pin.Free(); }
    }
    static volatile bool finished;
    static int queued;
    static readonly Queue<string> waiting=new Queue<string>();
    static void LocalPlayback(LocalVoice local) {
        try {
            while(!finished) {
                string text;
                lock(waiting) {
                    while(waiting.Count==0 && !finished) Monitor.Wait(waiting);
                    if(finished) break;
                    text=waiting.Dequeue();
                }
                using(var stream=new MemoryStream(local.Render(text)))
                using(var player=new SoundPlayer(stream)) {
                    if(!finished) player.PlaySync();
                }
            }
        } catch(Exception ex) { Console.Error.WriteLine(ex.Message); }
    }
    static void Commands(SpeechSynthesizer synth,LocalVoice local) {
        try {
            string s;
            if(local==null) synth.SpeakCompleted += delegate { Interlocked.Decrement(ref queued); };
            else new Thread(()=>LocalPlayback(local)) { IsBackground=true }.Start();
            using(var reader=new StreamReader(Console.OpenStandardInput(),Encoding.UTF8)){
                while((s=reader.ReadLine())!=null) {
                    if(String.IsNullOrWhiteSpace(s)) continue;
                    if(local!=null) {
                        lock(waiting) {
                            if(waiting.Count>=1) waiting.Dequeue();
                            waiting.Enqueue(s);
                            Monitor.Pulse(waiting);
                        }
                        continue;
                    }
                    // Restrict the backlog when the announcer is speaking quickly.
                    if(Interlocked.CompareExchange(ref queued,0,0)>=2) synth.SpeakAsyncCancelAll();
                    Interlocked.Increment(ref queued);
                    synth.SpeakAsync(s);
                }
            }
        } catch(Exception ex) { Console.Error.WriteLine(ex.Message); }
        finally { finished=true; }
    }
    static int Main(string[] args) {
        try {
            using(var synth=new SpeechSynthesizer()) {
                string code=args[0].Split('-')[0];
                if(args.Length>=3 && args[1]=="--sample") args[2]=Path.GetFullPath(args[2]);
                LocalVoice local=null;
                bool desktop=false;
                try {
                    var voice=synth.GetInstalledVoices().Where(v=>v.Enabled && v.VoiceInfo.Culture.TwoLetterISOLanguageName==code)
                        .OrderByDescending(v=>v.VoiceInfo.Culture.Name==args[0]).FirstOrDefault();
                    if(voice!=null) {
                        synth.SelectVoice(voice.VoiceInfo.Name);
                        synth.Rate=2;
                        desktop=true;
                    }
                } catch(Exception) { /* No usable desktop voice in this session. */ }
                if(!desktop) {
                    try { local=new LocalVoice(code); }
                    catch(Exception ex) { Console.Error.WriteLine("NO_VOICE "+ex.Message); return 2; }
                }
                if(args.Length>1 && args[1]=="--sample") {
                    string line=args.Length>=4 ? args[3] :
                        (code=="en" ? "Good evening. Welcome to the world news." : "晚上好，欢迎收看国际新闻。");
                    if(local!=null) File.WriteAllBytes(args[2],local.Render(line));
                    else { synth.SetOutputToWaveFile(args[2]); synth.Speak(line); }
                    Console.Error.WriteLine(local!=null?"eSpeak NG":"SAPI");
                    return 0;
                }
                IClient client=Open();
                Guid id=typeof(IReader).GUID; object obj;
                client.GetService(ref id,out obj);
                IReader reader=(IReader)obj;
                using(var signal=new AutoResetEvent(false)) {
                    client.SetEventHandle(signal.SafeWaitHandle.DangerousGetHandle());
                    if(args.Length>1 && args[1]=="--probe") return 0;
                    var input=new Thread(()=>Commands(synth,local)) { IsBackground=true };
                    Stream output=Console.OpenStandardOutput();
                    byte[] buf=new byte[32000];
                    client.Start();
                    input.Start();
                    try {
                        while(!finished) {
                            if(!signal.WaitOne(100)) {
                                Array.Clear(buf,0,3200);
                                output.Write(buf,0,3200);
                                continue;
                            }
                            uint n,flags; IntPtr data;
                            while(!finished) {
                                reader.GetNextPacketSize(out n);
                                if(n==0) break;
                                int hr=reader.GetBuffer(out data,out n,out flags,IntPtr.Zero,IntPtr.Zero);
                                Marshal.ThrowExceptionForHR(hr);
                                if(n==0) break;
                                int bytes=(int)n*2;
                                if(bytes>buf.Length) buf=new byte[bytes];
                                if((flags&2)!=0) Array.Clear(buf,0,bytes);
                                else Marshal.Copy(data,buf,0,bytes);
                                reader.ReleaseBuffer(n);
                                output.Write(buf,0,bytes);
                            }
                        }
                    } finally { client.Stop(); if(local==null) synth.SpeakAsyncCancelAll(); }
                }
            }
            return 0;
        } catch(Exception ex) { Console.Error.WriteLine(ex.ToString());return 1; }
    }
}
