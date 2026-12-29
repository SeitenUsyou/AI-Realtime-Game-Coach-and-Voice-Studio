// Local-only recognizer. It reads PCM WAV from stdin; no default microphone or network access.
using System;
using System.IO;
using System.Globalization;
using System.Speech.Recognition;
using System.Text;
using System.Linq;
using System.Speech.Synthesis;

class CoachDictation
{
    static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        try
        {
            var found = SpeechRecognitionEngine.InstalledRecognizers().FirstOrDefault(x => x.Culture.Name.Equals("zh-CN", StringComparison.OrdinalIgnoreCase));
            if (found == null) return 2;
            if (args.Length == 1 && args[0] == "--check") {
                Console.WriteLine("zh-CN");
                return 0;
            }
            using(var input = Console.OpenStandardInput())
            using(var bytes = new MemoryStream()) {
                if(args.Length == 1 && args[0] == "--self-test") {
                    // Feed a fixed synthetic phrase directly to the engine, entirely in memory.
                    using (var speaker=new SpeechSynthesizer()){
                        var voice=speaker.GetInstalledVoices().FirstOrDefault(
                            v=>v.Enabled && v.VoiceInfo.Culture.Name.Equals("zh-CN", StringComparison.OrdinalIgnoreCase));
                        if(voice==null)return 7;
                        speaker.SelectVoice(voice.VoiceInfo.Name);
                        speaker.SetOutputToWaveStream(bytes);
                        speaker.Speak("现在能听清楚我说的话吗");
                        speaker.SetOutputToNull();
                    }
                } else {
                    if(args.Length!=0)return 3;
                    var buf = new byte[8192];
                    int n;
                    while((n=input.Read(buf,0,buf.Length))>0){
                        if(bytes.Length + n > 960044)return 3;
                        bytes.Write(buf,0,n);
                    }
                }
                if(bytes.Length<3200)return 3;
                bytes.Position=0;
                using(var engine=new SpeechRecognitionEngine(found)){
                    engine.SetInputToWaveStream(bytes);
                    engine.LoadGrammar(new DictationGrammar());
                    engine.InitialSilenceTimeout=TimeSpan.FromSeconds(5);
                    engine.EndSilenceTimeout=TimeSpan.FromMilliseconds(850);
                    engine.EndSilenceTimeoutAmbiguous=TimeSpan.FromMilliseconds(1350);
                    engine.BabbleTimeout=TimeSpan.FromSeconds(7);
                    using(var done=new System.Threading.ManualResetEvent(false)){
                        bool failed=false, detected=false, rejected=false, recognized=false;
                        engine.SpeechDetected += (sender,e)=>{detected=true;};
                        engine.SpeechRecognitionRejected += (sender,e)=>{rejected=true;};
                        engine.SpeechRecognized += (sender,eventArgs) =>{
                            var result=eventArgs.Result;
                            var s=(result.Text??"").Replace("\n"," ").Replace("\r"," ").Trim();
                            if(s.Length>0){
                                recognized=true;
                                Console.WriteLine(result.Confidence.ToString("0.00",CultureInfo.InvariantCulture)+"\t"+s);
                            }
                        };
                        engine.RecognizeCompleted += (sender,eventArgs)=>{failed=eventArgs.Error!=null; done.Set();};
                        engine.RecognizeAsync(RecognizeMode.Multiple);
                        if(!done.WaitOne(19000)){engine.RecognizeAsyncCancel();return 5;}
                        if(failed)return 6;
                        if(!recognized)return rejected?8:detected?9:10;
                    }
                }
            }
            return 0;
        } catch(Exception e) {Console.Error.WriteLine(e.GetType().Name);return 4;}
    }
}
