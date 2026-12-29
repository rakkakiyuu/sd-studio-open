// Compact Windows-native installer. Engine is streamed; downloads start only after consent.
using Microsoft.Win32;using System;using System.Collections.Generic;using System.ComponentModel;using System.Diagnostics;using System.Drawing;using System.Drawing.Drawing2D;using System.IO;using System.Linq;using System.Net;using System.Reflection;using System.Runtime.InteropServices;using System.Security.Cryptography;using System.Text;using System.Threading;using System.Threading.Tasks;using System.Web.Script.Serialization;using System.Windows.Forms;
[assembly:AssemblyTitle("SD Studio Setup")][assembly:AssemblyProduct("SD Studio")][assembly:AssemblyVersion("1.0.10.0")][assembly:AssemblyFileVersion("1.0.10.0")]
namespace SDStudioSetup {
sealed class DataModule {public string id{get;set;}public Dictionary<string,string> titles{get;set;}public string[] paths{get;set;}}
sealed class ModuleCatalog {public DataModule[] modules{get;set;}}
sealed class ComfyUIRuntime {public string id{get;set;}public string name{get;set;}public string version{get;set;}public long size{get;set;}public string sha256{get;set;}public string[] urls{get;set;}public string archive_name{get;set;}public string extract_subdir{get;set;}public string python_relative{get;set;}public string main_relative{get;set;}public string[] extra_pip_packages{get;set;}}
sealed class RuntimeFile { public string path{get;set;} public long size{get;set;} }
sealed class ModelChoice {public string id{get;set;}public string name{get;set;}public string path{get;set;}public long size{get;set;}public bool required{get;set;}public bool embedded{get;set;}public RuntimeFile[] files{get;set;} public string[] selected_with{get;set;}}
sealed class Package {public string build_version{get;set;}public string public_version{get;set;}public int android_version_code{get;set;}public long core_offset{get;set;}public long core_length{get;set;}public string core_sha256{get;set;}public int installer_revision{get;set;}public bool maintenance{get;set;}public ModelChoice[] components{get;set;}}
// Read-only fallback for installations created before client.pid was recorded.
static class InstallationActivity {
    [DllImport("kernel32.dll",SetLastError=true)]static extern IntPtr OpenProcess(uint access,bool inherit,int pid);
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]static extern bool QueryFullProcessImageName(IntPtr process,uint flags,StringBuilder path,ref int size);
    [DllImport("kernel32.dll")]static extern bool CloseHandle(IntPtr handle);
    internal static bool IsOwnedImage(string root,string image){
        if(String.IsNullOrWhiteSpace(image))return false;
        try{return Path.GetFullPath(image).StartsWith(Path.GetFullPath(root).TrimEnd('\\','/')+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase);}
        catch(ArgumentException){return false;}catch(NotSupportedException){return false;}
    }
    internal static int[] RunningFrom(string root){
        var found=new List<int>();int self=Process.GetCurrentProcess().Id;
        foreach(var process in Process.GetProcesses())using(process){
            int pid;try{pid=process.Id;}catch(InvalidOperationException){continue;}
            if(pid==self)continue;
            var handle=OpenProcess(0x1000,false,pid);if(handle==IntPtr.Zero)continue;
            try{int size=32768;var path=new StringBuilder(size);if(QueryFullProcessImageName(handle,0,path,ref size)&&IsOwnedImage(root,path.ToString()))found.Add(pid);}
            finally{CloseHandle(handle);}
        }
        return found.ToArray();
    }
}
sealed class TargetOperationLock:IDisposable {
    readonly Mutex mutex;
    TargetOperationLock(Mutex value){mutex=value;}
    internal static TargetOperationLock Acquire(string root,string message){
        string normalized=Path.GetFullPath(root).TrimEnd('\\','/').ToUpperInvariant(),key;
        using(var hash=SHA256.Create())key=BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(normalized))).Replace("-","");
        var value=new Mutex(false,"Global\\SDStudioSetup-"+key);bool owned=false;
        try{try{owned=value.WaitOne(0);}catch(AbandonedMutexException){owned=true;}
            if(!owned)throw new InvalidOperationException(message);return new TargetOperationLock(value);
        }catch{if(owned)value.ReleaseMutex();value.Dispose();throw;}
    }
    public void Dispose(){mutex.ReleaseMutex();mutex.Dispose();}
}
sealed class Setup:Form {
const string CreatedRootMarker=".sd-studio-created-root";
const string IncompleteMarker="INSTALLATION-INCOMPLETE";
static readonly Color InfoGreen=Color.FromArgb(20,128,61);
sealed class InstallDestinationException:IOException {
    public InstallDestinationException(string message,Exception cause):base(message,cause){}
}
readonly string exe=Assembly.GetExecutingAssembly().Location;
static string deferredCleanupWorkspace;
readonly JavaScriptSerializer json=new JavaScriptSerializer();readonly Dictionary<string,string> args=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);readonly Dictionary<string,string[]> words=new Dictionary<string,string[]>();
Package package;ComfyUIRuntime comfyuiRuntime;string language="en",target,workspace,logPath,cancelFile,failure="",selectionRoot="";int page;volatile bool cancel;bool busy,closeAllowed,coreComplete,uninstall,maintenance,purgeData,quiet,acknowledged,confirmingCancel,networkActive,isUpgrade,directUpdateMode,exitImmediately;bool removeBody=true,updatingDataSelection;CheckBox selectAllData;readonly Dictionary<string,CheckBox> dataBoxes=new Dictionary<string,CheckBox>();DataModule[] dataCatalog;readonly HashSet<string> selectedData=new HashSet<string>(StringComparer.Ordinal);DateTime lastTransfer;readonly object logLock=new object();
readonly string[] modelIds={"ill","noob","pony-v6-xl","animabase","animatrobo","moss-image-sft"};readonly string[] featureIds={"feat-controlnet-sdxl","feat-controlnet-anima","feat-upscale","feat-detailer"};readonly string[] ids={"ill","noob","pony-v6-xl","animabase","animatrobo","moss-image-sft","feat-controlnet-sdxl","feat-controlnet-anima","feat-upscale","feat-detailer"};readonly Dictionary<string,bool> choices=new Dictionary<string,bool>();readonly Dictionary<string,bool> previousChoices=new Dictionary<string,bool>();readonly Dictionary<string,CheckBox> componentBoxes=new Dictionary<string,CheckBox>();
Panel body,header;FlowLayoutPanel content,footer;Label title,subtitle,status,detail,error,speed,totalDetail,modeNotice,runtimeEstimate,downloadEstimate,stepText;Button next,back,stop;TextBox location,activity;ProgressBar progress,totalProgress;CheckBox shortcut,open;Bitmap headerIcon;System.Windows.Forms.Timer heartbeat;string lastActivity="",lastHelperError="";float layoutDpi=96;bool showRemovalSummary,showUpdateSummary;
[DllImport("user32.dll",SetLastError=true)]static extern bool DestroyIcon(IntPtr icon);
[DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]static extern bool CreateDirectory(string path,IntPtr attributes);
static void EnsureNormalDirectoryIntegrity(string folder){
    try{
        var icacls=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System),"icacls.exe");
        if(!File.Exists(icacls)||!Directory.Exists(folder))return;
        using(var p=Process.Start(new ProcessStartInfo(icacls,Quote(folder)+" /setintegritylevel \"(OI)(CI)M\" /Q"){UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden}))
            if(p!=null)p.WaitForExit(5000);
    }catch{}
}
[STAThread]public static int Main(string[] command){
var self=Assembly.GetExecutingAssembly().Location;
if(Path.GetFileName(self).Equals("Uninstall.exe",StringComparison.OrdinalIgnoreCase)&&ReadPackageFile(self).maintenance){
var root=Path.GetDirectoryName(self);
var folder=Path.Combine(Path.GetTempPath(),".sd-studio-uninstall-"+Guid.NewGuid().ToString("N"));
try{Directory.CreateDirectory(folder);}catch{folder=Path.Combine(Directory.GetParent(root).FullName,".sd-studio-uninstall-"+Guid.NewGuid().ToString("N"));Directory.CreateDirectory(folder);}
EnsureNormalDirectoryIntegrity(folder);
var copy=Path.Combine(folder,"SD-Studio-Maintenance.exe");File.Copy(self,copy);
var forwarded=command.Where(a=>!a.TrimStart('/','-').Split('=')[0].Equals("DIR",StringComparison.OrdinalIgnoreCase)).Select(Quote);
var start=new ProcessStartInfo(copy,String.Join(" ",forwarded)+" /DIR="+Quote(root)+" /RELOCATED=1"){UseShellExecute=false,WorkingDirectory=Environment.GetFolderPath(Environment.SpecialFolder.System)};
using(var child=Process.Start(start)){}
return 0;
}
try{return RunMain(command);}finally{if(command.Any(a=>a.Equals("/RELOCATED=1",StringComparison.OrdinalIgnoreCase))&&Path.GetFileName(self)=="SD-Studio-Maintenance.exe"&&Path.GetFileName(Path.GetDirectoryName(self)).StartsWith(".sd-studio-uninstall-",StringComparison.Ordinal)){
var dir=Path.GetDirectoryName(self);
var sysDir=Environment.GetFolderPath(Environment.SpecialFolder.System);
var wsCleanup="";
if(!String.IsNullOrEmpty(deferredCleanupWorkspace)&&Directory.Exists(deferredCleanupWorkspace)&&Path.GetFileName(deferredCleanupWorkspace).StartsWith(".sd-studio-setup-",StringComparison.Ordinal)){
wsCleanup="; if(Test-Path -LiteralPath '"+deferredCleanupWorkspace.Replace("'","''")+"'){ Remove-Item -LiteralPath '"+deferredCleanupWorkspace.Replace("'","''")+"' -Recurse -Force -ErrorAction SilentlyContinue }";
}
var script="Set-Location -LiteralPath '"+sysDir.Replace("'","''")+"'; Wait-Process -Id "+Process.GetCurrentProcess().Id+" -ErrorAction SilentlyContinue; for($i=0;$i -lt 40;$i++){ if(Test-Path -LiteralPath '"+self.Replace("'","''")+"'){ Remove-Item -LiteralPath '"+self.Replace("'","''")+"' -Force -ErrorAction SilentlyContinue }; if(Test-Path -LiteralPath '"+dir.Replace("'","''")+"'){ Remove-Item -LiteralPath '"+dir.Replace("'","''")+"' -Force -ErrorAction SilentlyContinue }"+wsCleanup+"; if(!(Test-Path -LiteralPath '"+dir.Replace("'","''")+"')"+(String.IsNullOrEmpty(wsCleanup)?"":" -and !(Test-Path -LiteralPath '"+deferredCleanupWorkspace.Replace("'","''")+"')")+"){ break }; Start-Sleep -Milliseconds 150 }";
Process.Start(new ProcessStartInfo(Path.Combine(sysDir,"WindowsPowerShell","v1.0","powershell.exe"),"-NoProfile -NonInteractive -WindowStyle Hidden -EncodedCommand "+Convert.ToBase64String(Encoding.Unicode.GetBytes(script))){UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden,WorkingDirectory=sysDir});
}}
}
static string SystemLanguage(){var lang=System.Globalization.CultureInfo.CurrentUICulture.TwoLetterISOLanguageName.ToLowerInvariant();return lang=="zh"?"zh":lang=="ja"?"ja":"en";}
static string StartupErrorPrefix(string lang){return lang=="zh"?"安装程序无法启动。":lang=="ja"?"セットアップを開始できませんでした。":"Setup could not start. ";}
static string StartupErrorTitle(string lang){return lang=="zh"?"SD Studio 安装程序":lang=="ja"?"SD Studio セットアップ":"SD Studio Setup";}
static void LoadAppIcons(out Bitmap banner,out Icon windowIcon){
    banner=null;windowIcon=null;
    try{
        using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("SDStudioIcon")){
            if(stream==null)return;
            using(var original=new Bitmap(stream)){
                banner=new Bitmap(original,48,48);
                using(var small=new Bitmap(32,32))using(var g=Graphics.FromImage(small))using(var shape=new GraphicsPath()){
                    g.Clear(Color.Transparent);g.SmoothingMode=SmoothingMode.AntiAlias;
                    shape.AddEllipse(0,0,32,32);g.SetClip(shape);g.DrawImage(original,new Rectangle(0,0,32,32));
                    var handle=small.GetHicon();
                    try{using(var ic=Icon.FromHandle(handle))windowIcon=(Icon)ic.Clone();}finally{DestroyIcon(handle);}
                }
            }
        }
    }catch{}
}
static DialogResult ShowLocalizedDialog(IWin32Window owner,string lang,string windowTitle,string headerTitle,string headerSub,string messageText,bool yesNo,bool defaultSecond=false,string detailTitle=null,string detailValue=null,Color? messageColor=null){
    float dpi=96f;using(var g=Graphics.FromHwnd(IntPtr.Zero))dpi=g.DpiX;
    Func<int,int> s=px=>Math.Max(1,(int)Math.Round(px*dpi/96f));
    Bitmap banner;Icon winIcon;LoadAppIcons(out banner,out winIcon);
    using(var dlg=new Form{Text=windowTitle,Font=new Font(SystemFonts.MessageBoxFont.FontFamily,10F,FontStyle.Regular,GraphicsUnit.Point),AutoScaleMode=AutoScaleMode.None,BackColor=SystemColors.Control,FormBorderStyle=FormBorderStyle.FixedDialog,MaximizeBox=false,MinimizeBox=false,ShowInTaskbar=(owner==null),StartPosition=(owner!=null?FormStartPosition.CenterParent:FormStartPosition.CenterScreen)}){
        if(winIcon!=null)dlg.Icon=winIcon;
        int clientW=s(560);
        int innerW=clientW-s(28);
        bool hasHeader=!String.IsNullOrEmpty(headerTitle)||!String.IsNullOrEmpty(headerSub);
        Panel hdr=null;
        int hdrH=0;
        if(hasHeader){
            hdr=new Panel{Dock=DockStyle.Top,Padding=new Padding(s(14),s(8),s(14),s(8))};
            int hdrTextW=Math.Max(1,clientW-hdr.Padding.Horizontal-s(4));
            var tLbl=new Label{Text=headerTitle??"",AutoSize=true,Dock=DockStyle.Top,MaximumSize=new Size(hdrTextW,0),Margin=new Padding(0,s(3),0,s(5)),Font=new Font(dlg.Font,FontStyle.Bold)};
            var sLbl=new Label{Text=headerSub??"",AutoSize=true,Dock=DockStyle.Top,MaximumSize=new Size(hdrTextW,0),Margin=new Padding(0,s(3),0,s(5))};
            hdr.Controls.Add(sLbl);hdr.Controls.Add(tLbl);
            int tH=String.IsNullOrEmpty(headerTitle)?0:TextRenderer.MeasureText(headerTitle,tLbl.Font,new Size(hdrTextW,32767),TextFormatFlags.WordBreak|TextFormatFlags.NoPrefix|TextFormatFlags.TextBoxControl).Height;
            int sH=String.IsNullOrEmpty(headerSub)?0:TextRenderer.MeasureText(headerSub,sLbl.Font,new Size(hdrTextW,32767),TextFormatFlags.WordBreak|TextFormatFlags.NoPrefix|TextFormatFlags.TextBoxControl).Height;
            hdrH=Math.Max(s(52),hdr.Padding.Vertical+tH+sH+s(12));
            hdr.Height=hdrH;
        }
        var foot=new FlowLayoutPanel{Dock=DockStyle.Bottom,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,FlowDirection=FlowDirection.RightToLeft,WrapContents=true,Padding=new Padding(s(10)),BackColor=SystemColors.Control};
        Func<string,DialogResult,Button> mkBtn=(txt,res)=>new Button{Text=txt,DialogResult=res,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,MinimumSize=new Size(s(96),s(32)),Padding=new Padding(s(10),0,s(10),0),Margin=new Padding(s(4)),UseVisualStyleBackColor=true};
        if(yesNo){
            var noBtn=mkBtn(lang=="zh"?"否":lang=="ja"?"いいえ":"No",DialogResult.No);
            var yesBtn=mkBtn(lang=="zh"?"是":lang=="ja"?"はい":"Yes",DialogResult.Yes);
            foot.Controls.Add(noBtn);foot.Controls.Add(yesBtn);
            dlg.AcceptButton=defaultSecond?noBtn:yesBtn;dlg.CancelButton=noBtn;
        }else{
            var okBtn=mkBtn(lang=="zh"?"确定":"OK",DialogResult.OK);
            foot.Controls.Add(okBtn);
            dlg.AcceptButton=okBtn;dlg.CancelButton=okBtn;
        }
        var mid=new Panel{Dock=DockStyle.Fill,Padding=new Padding(s(14),hasHeader?s(4):s(16),s(14),s(4))};
        var stack=new FlowLayoutPanel{Dock=DockStyle.Top,FlowDirection=FlowDirection.TopDown,WrapContents=false,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,Margin=Padding.Empty};
        int bodyH=hasHeader?s(8):s(20);
        if(!String.IsNullOrEmpty(detailTitle)&&!String.IsNullOrEmpty(detailValue)){
            var box=new GroupBox{Text=detailTitle,Width=innerW,Height=s(68),Padding=new Padding(s(10),s(6),s(10),s(8)),Margin=new Padding(0,s(4),0,s(8))};
            var tb=new TextBox{Text=detailValue,ReadOnly=true,Dock=DockStyle.Fill,BackColor=SystemColors.Window};
            box.Controls.Add(tb);
            stack.Controls.Add(box);
            bodyH+=box.Height+s(12);
        }
        if(!String.IsNullOrEmpty(messageText)){
            var msgLbl=new Label{Text=messageText,AutoSize=true,MaximumSize=new Size(innerW,0),Margin=new Padding(0,s(4),0,s(4)),ForeColor=messageColor??SystemColors.ControlText};
            stack.Controls.Add(msgLbl);
            int mH=TextRenderer.MeasureText(messageText,dlg.Font,new Size(innerW,32767),TextFormatFlags.WordBreak|TextFormatFlags.NoPrefix|TextFormatFlags.TextBoxControl).Height;
            bodyH+=mH+s(12);
        }
        mid.Controls.Add(stack);
        dlg.Controls.Add(foot);if(hdr!=null)dlg.Controls.Add(hdr);dlg.Controls.Add(mid);mid.BringToFront();
        int footH=Math.Max(s(56),foot.GetPreferredSize(new Size(clientW,0)).Height);
        dlg.ClientSize=new Size(clientW,Math.Max(hasHeader?s(220):s(136),hdrH+bodyH+footH+s(14)));
        try{return owner!=null?dlg.ShowDialog(owner):dlg.ShowDialog();}finally{if(banner!=null)banner.Dispose();if(winIcon!=null)winIcon.Dispose();}
    }
}
static int RunMain(string[] command){
Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
if(command.Any(a=>new[]{"VERYSILENT","VERIFY"}.Contains(a.TrimStart('/','-').Split('=')[0],StringComparer.OrdinalIgnoreCase))){try{using(var silent=new Setup(command)){if(silent.args.ContainsKey("VERIFY")){silent.workspace=silent.Workspace();silent.Log("VERIFY_OK build="+silent.package.build_version);silent.Cleanup();return 0;}try{silent.Execute();silent.Cleanup();return 0;}catch(Exception e){silent.failure=e.Message;silent.Log("ERROR "+e.Message);silent.KeepFailureLogs();silent.Cleanup();return 1;}}}catch{return 1;}}
Setup window=null;try{window=new Setup(command);if(window.exitImmediately)return 0;Application.Run(window);if(window.showRemovalSummary)ShowLocalizedDialog(null,window.language,window.T("setupTitle"),window.T("removeDone"),"",window.T("removalFinished"),false);if(window.showUpdateSummary)ShowLocalizedDialog(null,window.language,window.T("setupTitle"),null,null,window.T("updateDone")+"\r\n"+window.T("updateDoneSub"),false);return window.failure==""?0:1;}catch(Exception e){var lang=window!=null?window.language:SystemLanguage();ShowLocalizedDialog(null,lang,StartupErrorTitle(lang),StartupErrorTitle(lang),"",StartupErrorPrefix(lang)+e.Message,false,false,null,null,Color.Firebrick);return 1;}
}
Setup(string[] command):this(command,null){}
Setup(string[] command,Package supplied){
foreach(var arg in command){var s=arg.TrimStart('/','-');var i=s.IndexOf('=');args[i<0?s:s.Substring(0,i)]=i<0?"1":s.Substring(i+1).Trim('"');}
InitWords();InitFlowWords();InitRevisionWords();InitNativeWords();dataCatalog=json.Deserialize<ModuleCatalog>(ResourceText("DataModules")).modules;try{var rtText=ResourceText("ComfyUIRuntime");if(!String.IsNullOrWhiteSpace(rtText))comfyuiRuntime=json.Deserialize<ComfyUIRuntime>(rtText);}catch{}package=supplied??ReadPackageFile(exe);quiet=args.ContainsKey("VERYSILENT")||args.ContainsKey("VERIFY");maintenance=package.maintenance;uninstall=maintenance;purgeData=args.ContainsKey("PURGEDATA")&&args["PURGEDATA"]=="1";
target=args.ContainsKey("DIR")?args["DIR"]:maintenance?Path.GetDirectoryName(exe):Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs","SD Studio");
language=args.ContainsKey("LANG")&&new[]{"en","zh","ja"}.Contains(args["LANG"])?args["LANG"]:"en";logPath=args.ContainsKey("LOG")?Path.GetFullPath(args["LOG"]):null;
if(!maintenance&&args.ContainsKey("UNINSTALL"))throw new InvalidOperationException(T("useUninstaller"));
if(maintenance&&!args.ContainsKey("LANG")){
    var savedLang=ReadSavedLanguage(target);
    if(savedLang!=null)language=savedLang;
}
if(!maintenance&&!quiet&&!args.ContainsKey("DIR")){
    var detected=DetectExistingInstallation();
    if(detected!=null){
        var promptLang=args.ContainsKey("LANG")?language:(ReadSavedLanguage(detected)??language);
        var prevLang=language;language=promptLang;
        var winTitle=T("setupTitle");
        var folderLabel=T("existingFolder");
        language=prevLang;
        var promptTitle=promptLang=="zh"?"检测到已安装的 SD Studio":promptLang=="ja"?"既存の SD Studio を検出":"Existing SD Studio detected";
        var promptSub=promptLang=="zh"?"是否直接覆盖更新本机已安装的出图台？":promptLang=="ja"?"この PC に既存の SD Studio が見つかりました。上書き更新しますか？":"An existing SD Studio installation was found. Update it directly?";
        var promptHint=promptLang=="zh"?"选择「是」将直接开始覆盖更新（保留模型、图库与设置）；选择「否」将进入正常全新安装流程。":promptLang=="ja"?"「はい」を選ぶとそのまま上書き更新を開始します（モデル・画像・設定は保持されます）。「いいえ」を選ぶと通常の新規インストールへ進みます。":"Choose Yes to update directly (models, gallery and settings are kept). Choose No for a normal fresh installation.";
        if(ShowLocalizedDialog(null,promptLang,winTitle,promptTitle,promptSub,promptHint,true,false,folderLabel,detected)==DialogResult.Yes){
            target=detected;
            directUpdateMode=true;
            acknowledged=true;
            language=promptLang;
            string existingVer;
            int cmp=CompareInstalledBuild(out existingVer);
            bool incomplete=File.Exists(Path.Combine(target,IncompleteMarker));
            if(cmp!=int.MinValue&&cmp==0&&!incomplete){
                ShowLocalizedDialog(null,language,T("setupTitle"),null,null,T("sameVersion"),false,false,null,null,Color.Firebrick);
                exitImmediately=true;
                return;
            }
            if(cmp!=int.MinValue&&cmp>0){
                ShowLocalizedDialog(null,language,T("setupTitle"),null,null,T("downgrade"),false,false,null,null,Color.Firebrick);
                exitImmediately=true;
                return;
            }
            isUpgrade=true;
        }
    }
}
foreach(var id in ids)choices[id]=false;
removeBody=!args.ContainsKey("REMOVEAPP")||args["REMOVEAPP"]!="0";
if(args.ContainsKey("DATA"))foreach(var id in args["DATA"].Split(',').Where(v=>v!="")){if(!dataCatalog.Any(m=>m.id==id))throw new ArgumentException(T("unknownDataModule")+id);selectedData.Add(id);}
if(args.ContainsKey("PURGEDATA")&&args["PURGEDATA"]=="1")foreach(var module in dataCatalog)selectedData.Add(module.id);
if(quiet)return;
using(var graphics=Graphics.FromHwnd(IntPtr.Zero))layoutDpi=graphics.DpiX;
Font=new Font(SystemFonts.MessageBoxFont.FontFamily,10F,FontStyle.Regular,GraphicsUnit.Point);AutoScaleMode=AutoScaleMode.None;BackColor=SystemColors.Control;StartPosition=FormStartPosition.CenterScreen;MaximizeBox=false;MinimizeBox=true;FormBorderStyle=FormBorderStyle.FixedDialog;
LoadIcon();footer=new FlowLayoutPanel{Dock=DockStyle.Bottom,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,FlowDirection=FlowDirection.RightToLeft,WrapContents=true,Padding=new Padding(D(10)),BackColor=SystemColors.Control};Controls.Add(footer);
back=MakeButton("",delegate{Back();});next=MakeButton("",delegate{Next();});stop=MakeButton("",delegate{RequestClose();});footer.Controls.AddRange(new Control[]{stop,next,back});
header=new Panel{Dock=DockStyle.Top,Padding=new Padding(D(14),D(8),D(14),D(8))};title=MakeLabel("",true);title.Dock=DockStyle.Top;subtitle=MakeLabel("");subtitle.Dock=DockStyle.Top;header.Controls.Add(subtitle);header.Controls.Add(title);Controls.Add(header);
body=new Panel{Dock=DockStyle.Fill,AutoScroll=true,Padding=new Padding(D(12),D(4),D(12),D(4))};content=new FlowLayoutPanel{Dock=DockStyle.Top,FlowDirection=FlowDirection.TopDown,WrapContents=false,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,Margin=Padding.Empty};body.Controls.Add(content);Controls.Add(body);body.BringToFront();
heartbeat=new System.Windows.Forms.Timer{Interval=1000};heartbeat.Tick+=delegate{if(busy&&networkActive&&(DateTime.UtcNow-lastTransfer).TotalSeconds>3&&speed!=null)speed.Text="0.00 MB/s - "+T("phase_connecting");};heartbeat.Start();
FormClosing+=delegate(object sender,FormClosingEventArgs e){if(busy&&!closeAllowed){e.Cancel=true;RequestClose();}};FormClosed+=delegate{heartbeat.Stop();heartbeat.Dispose();Cleanup();if(headerIcon!=null)headerIcon.Dispose();};
page=maintenance?2:directUpdateMode?3:0;ShowPage();if(args.ContainsKey("STARTUPLOG"))Shown+=delegate{File.WriteAllText(args["STARTUPLOG"],json.Serialize(new{shown=true,client_width=ClientSize.Width,client_height=ClientSize.Height}),new UTF8Encoding(false));};if(directUpdateMode||args.ContainsKey("AUTOSTART"))Shown+=delegate{if(page!=3){page=3;ShowPage();}Start();};
}
void LoadIcon(){using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("SDStudioIcon")){if(stream==null)return;using(var original=new Bitmap(stream)){headerIcon=new Bitmap(original,48,48);using(var small=new Bitmap(32,32))using(var g=Graphics.FromImage(small))using(var shape=new GraphicsPath()){g.Clear(Color.Transparent);g.SmoothingMode=SmoothingMode.AntiAlias;shape.AddEllipse(0,0,32,32);g.SetClip(shape);g.DrawImage(original,new Rectangle(0,0,32,32));var handle=small.GetHicon();try{using(var icon=Icon.FromHandle(handle))Icon=(Icon)icon.Clone();}finally{DestroyIcon(handle);}}}}}
int D(int pixels){return Math.Max(1,(int)Math.Round(pixels*layoutDpi/96));}
Button MakeButton(string text,Action action){var b=new Button{Text=text,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,MinimumSize=new Size(D(96),D(32)),Padding=new Padding(D(10),0,D(10),0),Margin=new Padding(D(4)),UseVisualStyleBackColor=true};b.Click+=delegate{action();};return b;}
Label MakeLabel(string text,bool bold=false){return new Label{Text=text,AutoSize=true,MaximumSize=new Size(ContentWidth,0),Margin=new Padding(0,D(3),0,D(5)),Font=bold?new Font(Font,FontStyle.Bold):Font};}
void Add(Control control){control.Margin=new Padding(0,D(4),0,D(4));content.Controls.Add(control);}
int ContentWidth{get{return Math.Max(1,ClientSize.Width-D(30)-SystemInformation.VerticalScrollBarWidth);}}
int GroupContentWidth{get{return Math.Max(1,ContentWidth-D(24));}}
GroupBox Group(string name,Control child,int height){var group=new GroupBox{Text=name,Width=ContentWidth,Height=height,Padding=new Padding(D(10),D(6),D(10),D(8))};child.Dock=DockStyle.Fill;group.Controls.Add(child);return group;}
int TextHeight(string text,Font font,int width){
    if(text.Length==0)return 0;
    return TextRenderer.MeasureText(text,font,new Size(Math.Max(1,width),32767),TextFormatFlags.WordBreak|TextFormatFlags.NoPrefix|TextFormatFlags.TextBoxControl).Height;
}
void FitHeader(){
    int width=Math.Max(1,ClientSize.Width-header.Padding.Horizontal-D(4));
    title.MaximumSize=subtitle.MaximumSize=new Size(width,0);
    header.Height=Math.Max(D(64),header.Padding.Vertical+TextHeight(title.Text,title.Font,width)+TextHeight(subtitle.Text,subtitle.Font,width)+D(12));
}
FlowLayoutPanel Stack(){return new FlowLayoutPanel{FlowDirection=FlowDirection.TopDown,WrapContents=false,AutoScroll=false};}
string T(string key){return words.ContainsKey(key)?words[key][language=="zh"?1:language=="ja"?2:0]:key;}
void Word(string key,string en,string zh,string ja){words[key]=new[]{en,zh,ja};}
void InitNativeWords(){
Word("dismiss","Close","关闭","閉じる");Word("existingFolder","Installation folder","安装位置","インストール先");
Word("useUninstaller","Run Uninstall.exe from the SD Studio folder.","请运行 SD Studio 主目录中的 Uninstall.exe。","SD Studio フォルダーの Uninstall.exe を実行してください。");
Word("spaceEstimate","Free disk space needed to complete setup: ","完成安装所需的可用磁盘空间：","インストール完了に必要なディスク空き容量：");
Word("openingApp","Opening SD Studio…","正在打开出图台…","SD Studio を開いています…");
Word("destinationWrite","Setup cannot write to this folder. Choose a writable installation folder and retry.","无法写入此目录，请选择有写入权限的安装目录后重试。","このフォルダーに書き込めません。書き込み可能なインストール先を選んで再試行してください。");
Word("pickParent","Choose the parent folder. Setup creates an SD Studio subfolder.","请选择上级文件夹，安装器会在其中创建 SD Studio 子目录。","親フォルダーを選択してください。セットアップが SD Studio フォルダーを作成します。");
Word("launchFailed","SD Studio could not be opened. See the startup log and retry.","出图台未能打开，请查看启动日志后重试。","SD Studio を開けませんでした。起動ログを確認して再試行してください。");
Word("selectAllData","Select all","全选","すべて選択");
Word("removeFailed","Removal paused","卸载已暂停","アンインストールを一時停止しました");
Word("removeFailureHelp","Close this installation's running programs and retry. Unselected data is kept. Details:","请关闭此安装的运行程序后重试，未勾选的数据会保留。诊断信息：","このインストールの実行中プログラムを終了して再試行してください。未選択データは保持します。詳細：");
Word("removeRunning","Close this installation's client and backend, then retry.","请先关闭此安装的出图台后台及生图后端，再重试卸载。","このインストールのクライアントと生成バックエンドを終了して再試行してください。");
Word("removeBusy","Generation tasks are running or queued. Finish or cancel them before removal.","仍有生图任务运行或排队，请完成或取消后再卸载。","生成タスクが実行中または待機中です。完了またはキャンセル後に削除してください。");

Word("removeSub","Choose what to remove from this installation.","选择要从此安装中移除的内容。","このインストールから削除する項目を選択してください。");
Word("bodyGroup","Application","程序本体","アプリ本体");Word("removeBody","Uninstall the application and runtime","卸载程序本体及运行环境","アプリ本体と実行環境を削除する");Word("dataGroup","Optional data cleanup (nothing selected by default)","可选数据清理（默认全部保留）","任意のデータ整理（標準ではすべて保持）");Word("moduleWarning","Selected data is permanently deleted inside this installation only. Unchecked modules and external folders remain.","选中的数据将永久删除；未勾选模块和安装目录外的数据保留。","選択したデータは元に戻せません。未選択の項目と外部フォルダーは保持します。");Word("chooseRemoval","Select the application or at least one data module.","请选择程序本体或至少一个数据模块。","本体またはデータ項目を選択してください。");Word("cleanData","Clean data","清理所选数据","選択データを整理");Word("removalFinished","The selected application/data modules were removed. Unselected data was kept.","已清理所选程序或数据模块，未选中的数据已保留。","選択した本体・データを削除しました。未選択のデータは保持しました。");

Word("install","Install","安装","インストール");
Word("removeAction","Uninstall","卸载","アンインストール");
Word("notice","User Agreement and Disclaimer","用户协议与免责声明","利用規約および免責事項");Word("noticeSub","Review the terms before installing.","安装前请阅读以下条款。","インストール前に以下の条項をご確認ください。");Word("readNotice","I agree to the User Agreement and Disclaimer","我同意用户协议与免责声明","利用規約および免責事項に同意します");Word("notReadNotice","I do not agree","我不同意","同意しません");
Word("compactModels","Optional models","可选模型","任意のモデル");Word("keepData","Keep models, images and personal settings","保留模型、图片及个人设置","モデル・画像・個人設定を保持する");Word("purgeData","Complete removal: delete models, images and settings in this folder","完全卸载：删除本目录内的模型、图片和设置","完全削除：このフォルダーのモデル・画像・設定も削除する");Word("purgeWarning","Complete removal cannot be undone. Back up any files you want to keep.","完全卸载无法撤销，请先备份需要保留的文件。","完全削除は元に戻せません。必要なファイルを先にバックアップしてください。");Word("removeAllDone","The application and data in the selected folder were removed.","程序及所选目录内的数据已清理。","アプリと選択フォルダー内のデータを削除しました。");Word("phase_unpack","Installing runtime files…","正在安装运行组件…","実行環境を配置中…");Word("phase_comfyui_dl","Downloading ComfyUI runtime…","正在在线下载 ComfyUI 运行环境…","ComfyUI 実行環境をダウンロード中…");Word("phase_comfyui_verify","Verifying ComfyUI runtime…","正在校验 ComfyUI 运行环境…","ComfyUI 実行環境を検証中…");Word("phase_comfyui_extract","Extracting ComfyUI runtime…","正在解压 ComfyUI 运行环境…","ComfyUI 実行環境を展開中…");Word("phase_comfyui_deps","Installing ComfyUI helper packages…","正在配置 ComfyUI 辅助依赖…","ComfyUI 補助パッケージを設定中…");Word("comfyuiDownloadFailed","ComfyUI download or SHA-256 verification failed. Check your network and retry.","ComfyUI 下载或 SHA-256 校验失败，请检查网络后重试。","ComfyUI のダウンロードまたは SHA-256 検証に失敗しました。接続を確認して再試行してください。");Word("sameVersion","This folder already has the same version installed. No reinstall is needed.","此目录已安装相同版本，无需重复安装。","このフォルダーには同じバージョンがすでにインストールされています。");Word("updateAction","Update","更新","更新する");Word("updateProgress","Updating SD Studio","正在更新 SD Studio","SD Studio を更新中");Word("updateProgressSub","Updating application files. Existing models, gallery and settings will be kept.","正在更新程序本体，已有模型、图库与设置均会保留。","プログラム本体を更新しています。モデル・ギャラリー・設定は保持されます。");Word("updateDone","Update complete","更新完成","更新が完了しました");Word("updateDoneSub","SD Studio has been updated. Your existing data was preserved.","SD Studio 已更新至新版本，原有模型与个人数据均已保留。","SD Studio を最新版に更新しました。既存のデータは保持されています。");Word("updateMobileHint","After opening SD Studio, tap Check for shell updates on your paired Android device to update to the new companion version.","启动 SD Studio 后，在已配对的安卓端设置中点击「检查壳更新」，即可直接获取最新安卓端。","SD Studio を起動後、ペアリング済みの Android 端末で「シェル更新を確認」を押すと最新版へ更新できます。");Word("totalDownload","Overall progress","总进度","全体の進捗");Word("activity","Installation status","安装状态","処理状況");Word("attachments","Install the Android APK from the release ZIP to pair your phone.","配对手机请安装发布压缩包内的 Android APK。","スマホとの連携には配布 ZIP 内の Android APK をインストールしてください。");
Word("unknownDataModule","Unknown data module: ","未知数据模块：","不明なデータモジュール：");Word("unknownComponent","Unknown download component","未知的下载组件","不明なダウンロードコンポーネント");Word("uninstallOnly","Uninstall-only component","此程序仅用于卸载维护","アンインストール専用コンポーネントです");Word("shaMismatch","Installer SHA-256 mismatch","安装包 SHA-256 校验失败","インストーラーの SHA-256 検証に失敗しました");Word("coreInstallerExit","Core installer exited with code ","核心安装程序异常退出，代码 ","コアインストーラーが異常終了しました（コード ");Word("uninstallerExit","Uninstaller exited with code ","卸载程序异常退出，代码 ","アンインストーラーが異常終了しました（コード ");Word("uninstallCleanupIncomplete","Uninstaller cleanup did not complete","卸载收尾未完成","アンインストールの後処理が完了しませんでした");Word("removalIncomplete","Application removal did not complete","程序本体未能完全移除","アプリ本体の削除が完了しませんでした");Word("cleanupExit","Data cleanup exited with code ","数据清理异常退出，代码 ","データ整理が異常終了しました（コード ");
}
void ResizePage(int width,int height){
    var work=Visible?Screen.FromControl(this).WorkingArea:Screen.FromPoint(Cursor.Position).WorkingArea;
    var old=Bounds;
    var outer=SizeFromClientSize(new Size(D(width),D(height)));
    var size=new Size(Math.Min(outer.Width,Math.Max(1,work.Width-D(16))),Math.Min(outer.Height,Math.Max(1,work.Height-D(16))));
    MinimumSize=Size.Empty;
    MaximumSize=Size.Empty;
    if(Visible){
        int left=Math.Max(work.Left,Math.Min(old.Left+(old.Width-size.Width)/2,work.Right-size.Width));
        int top=Math.Max(work.Top,Math.Min(old.Top+(old.Height-size.Height)/2,work.Bottom-size.Height));
        Bounds=new Rectangle(new Point(left,top),size);
    }else Size=size;
    MinimumSize=Size;
    MaximumSize=Size;
    PerformLayout();
    content.Width=ContentWidth;
}
static string ResourceText(string name){using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream(name))using(var reader=new StreamReader(stream,Encoding.UTF8))return reader.ReadToEnd();}
string Notice(){return ResourceText("Notice."+language);}
string ReadSavedLanguage(string root){
    if(String.IsNullOrWhiteSpace(root))return null;
    try{var webLang=File.ReadAllText(Path.Combine(root,"client","data","web-ui-language.txt")).Trim().ToLowerInvariant();if(new[]{"en","zh","ja"}.Contains(webLang))return webLang;}catch{}
    try{var saved=json.Deserialize<Dictionary<string,object>>(File.ReadAllText(Path.Combine(root,"installer","install-options.json")));var lang=Convert.ToString(saved["language"]);if(new[]{"en","zh","ja"}.Contains(lang))return lang;}catch{}
    return null;
}
static bool IsValidExistingInstall(string root){
    if(String.IsNullOrWhiteSpace(root)||!Directory.Exists(root))return false;
    try{
        if((File.GetAttributes(root)&FileAttributes.ReparsePoint)!=0)return false;
        var prod=Path.Combine(root,"installed-product.txt");
        var build=Path.Combine(root,"installed-build.txt");
        return File.Exists(prod)&&File.ReadAllText(prod).Trim()=="sd-studio"&&File.Exists(build);
    }catch{return false;}
}
static string DetectExistingInstallation(){
    var candidates=new List<string>();
    try{
        using(var key=Registry.CurrentUser.OpenSubKey(@"Software\SD Studio",false)){
            var dir=key!=null?Convert.ToString(key.GetValue("InstallDir")):null;
            if(!String.IsNullOrWhiteSpace(dir))candidates.Add(dir);
        }
    }catch{}
    try{
        foreach(var shortcut in new[]{"SD Studio.lnk","SD Studio 1.0 Beta.lnk"}){
            var lnk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), shortcut);
            if (!File.Exists(lnk)) continue;
            var wd = StudioShortcut.WorkingDirectory(lnk);
            if (!String.IsNullOrWhiteSpace(wd)) candidates.Add(wd);
        }
    }catch{}
    candidates.Add(@"D:\SD Studio");
    candidates.Add(@"C:\SD Studio");
    candidates.Add(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs","SD Studio"));
    foreach(var raw in candidates){
        try{var full=Path.GetFullPath(raw.Trim());if(IsValidExistingInstall(full))return full;}catch{}
    }
    return null;
}
static void SaveInstallRegistry(string root){
    try{using(var key=Registry.CurrentUser.CreateSubKey(@"Software\SD Studio"))if(key!=null)key.SetValue("InstallDir",Path.GetFullPath(root));}catch{}
}
static void ClearInstallRegistry(string root){
    try{
        using(var key=Registry.CurrentUser.OpenSubKey(@"Software\SD Studio",true)){
            if(key==null)return;
            var saved=Convert.ToString(key.GetValue("InstallDir"));
            if(!String.IsNullOrWhiteSpace(saved)&&String.Equals(Path.GetFullPath(saved).TrimEnd('\\'),Path.GetFullPath(root).TrimEnd('\\'),StringComparison.OrdinalIgnoreCase))
                key.DeleteValue("InstallDir",false);
        }
    }catch{}
}
int CompareInstalledBuild(out string existingVer){
    existingVer="";
    if(String.IsNullOrWhiteSpace(target)||!Directory.Exists(target))return int.MinValue;
    string buildPath=Path.Combine(target,"installed-build.txt");
    if(!File.Exists(buildPath))return int.MinValue;
    existingVer=File.ReadAllText(buildPath).Trim();
    Version previous,current;
    if(!Version.TryParse(existingVer,out previous)||!Version.TryParse(package.build_version,out current))return int.MinValue;
    return previous.CompareTo(current);
}
void UpdateEstimate(){
    if(downloadEstimate==null)return;
    string existingVer;
    int cmp=CompareInstalledBuild(out existingVer);
    bool hasExisting=(cmp!=int.MinValue);
    bool incomplete=File.Exists(Path.Combine(target,IncompleteMarker));
    isUpgrade=(hasExisting&&cmp<0);
    if(modeNotice!=null){
        if(hasExisting&&cmp<0){
            modeNotice.ForeColor=InfoGreen;
            modeNotice.Text=language=="zh"
                ?"检测到已有安装（"+existingVer+"），本次将执行覆盖更新至 "+package.build_version+"（保留模型、图库与设置）。"
                :language=="ja"
                ?"既存のインストール（"+existingVer+"）を検出しました。"+package.build_version+" へ上書き更新します（モデル・画像・設定は保持されます）。"
                :"Existing installation ("+existingVer+") detected. Setup will update to "+package.build_version+" and keep your models, gallery and settings.";
            modeNotice.Visible=true;
        }else if(hasExisting&&cmp==0&&!incomplete){
            modeNotice.ForeColor=Color.Firebrick;
            modeNotice.Text=T("sameVersion");
            modeNotice.Visible=true;
        }else if(hasExisting&&cmp>0){
            modeNotice.ForeColor=Color.Firebrick;
            modeNotice.Text=T("downgrade");
            modeNotice.Visible=true;
        }else{
            modeNotice.Text="";
            modeNotice.Visible=false;
        }
    }
    if(page==2&&!uninstall&&next!=null){
        next.Text=T(isUpgrade?"updateAction":"install");
    }
    long comfyBytes=EstimatedComfyUIDownload();
    long modelBytes=EstimatedModelDownload();
    long totalBytes=comfyBytes+modelBytes;
    bool blockedExisting=(hasExisting&&((cmp==0&&!incomplete)||cmp>0));
    if(runtimeEstimate!=null){
        if(blockedExisting){
            runtimeEstimate.Text="";
            runtimeEstimate.Visible=false;
        }else{
            runtimeEstimate.Visible=true;
            runtimeEstimate.ForeColor=comfyBytes>0?SystemColors.ControlText:InfoGreen;
            runtimeEstimate.Text=comfyBytes>0
                ? T("runtimeNeedDownload")+(comfyBytes/1073741824.0).ToString("0.00")+" GiB"
                : T("runtimePresent");
        }
    }
    downloadEstimate.Text=T("estimated")+(modelBytes/1073741824.0).ToString("0.00")+" GiB";
    stepText.Text=T("spaceEstimate")+RequiredDiskGiB(totalBytes)+" GiB";
}
long RequiredDiskBytes(long downloadBytes){
    // A fresh install requires a hard reserve of 20 GiB for ComfyUI download and extraction, at least one base model, and cache headroom, while an overwrite update of an existing ComfyUI reserves 2 GiB plus selected models.
    long floorGiB=NeedsComfyUIDownload()?20L:2L;
    return floorGiB*1073741824L+EstimatedModelDownload();
}
double RequiredDiskGiB(long downloadBytes){
    return Math.Ceiling(RequiredDiskBytes(downloadBytes)/1073741824.0);
}
string ResolveDestination(string path,bool chooseParent){
    path=Path.GetFullPath(path.Trim());
    if(!chooseParent||IsInstalledOrRetained(path))return path;
    if(String.Equals(Path.GetFileName(path.TrimEnd('\\','/')),"SD Studio",StringComparison.OrdinalIgnoreCase))return path;
    return Path.Combine(path,"SD Studio");
}
void ReadLocation(){
    var raw=(location.Text??"").Trim();
    if(raw=="")return;
    var input=Path.GetFullPath(raw);
    if(!input.Equals(target,StringComparison.OrdinalIgnoreCase))target=ResolveDestination(input,!uninstall);
    location.Text=target;
}
void Browse(){
    string selected=InstallerFolderPicker.Select(Handle,T(uninstall?"existingFolder":"pickParent"),Directory.Exists(target)?target:null);
    if(selected==null)return;
    target=ResolveDestination(selected,!uninstall);
    selectionRoot="";
    ShowPage();
}
TableLayoutPanel OptionGrid(IEnumerable<string> labels){
    int required=labels.Max(label=>TextRenderer.MeasureText(label,Font).Width)+D(40);
    int columns=required*2<=GroupContentWidth?2:1;
    var grid=new TableLayoutPanel{ColumnCount=columns,Width=GroupContentWidth,Margin=Padding.Empty};
    for(int n=0;n<columns;n++)grid.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100f/columns));
    return grid;
}
CheckBox Option(string text,bool selected,int width){
    int inset=D(34);
    return new CheckBox{Text=text,Checked=selected,AutoSize=false,
        Width=Math.Max(1,width-D(5)),Height=Math.Max(D(28),TextHeight(text,Font,width-inset)+D(8)),
        Margin=new Padding(0,D(2),D(4),D(2))};
}
void AddOptionsGroup(string titleText,TableLayoutPanel grid){
    int height=grid.GetPreferredSize(new Size(GroupContentWidth,0)).Height+D(30);
    Add(Group(titleText,grid,height));
}
void ShowPage(){
SuspendLayout();body.AutoScrollPosition=Point.Empty;foreach(var control in content.Controls.Cast<Control>().ToArray())control.Dispose();componentBoxes.Clear();dataBoxes.Clear();selectAllData=null;modeNotice=null;runtimeEstimate=null;downloadEstimate=null;stepText=null;shortcut=null;open=null;
ResizePage(page==0?560:page==4?650:page==3?(directUpdateMode?560:780):820,page==0?270:page==1?640:page==2?700:page==3?(directUpdateMode?240:uninstall?300:530):340);
error=MakeLabel("");error.ForeColor=Color.Firebrick;
Text=T("setupTitle");title.Text=T(page==0?"language":page==1?"notice":page==2?(uninstall?"uninstall":"directory"):page==3?(uninstall?"removeProgress":isUpgrade?"updateProgress":"progress"):(uninstall?"removeDone":isUpgrade?"updateDone":"done"));subtitle.Text=page==3&&uninstall?"":T(page==0?"languageSub":page==1?"noticeSub":page==2?(uninstall?"removeSub":"directorySub"):page==3?(isUpgrade?"updateProgressSub":"progressSub"):page==4&&uninstall?"removalFinished":isUpgrade?"updateDoneSub":"doneSub");
FitHeader();
back.Text=T("back");back.Visible=page>0&&page<3&&!maintenance&&!directUpdateMode;next.Text=T(page==4?"close":page==2?(uninstall?"removeAction":isUpgrade?"updateAction":"install"):"continue");next.Visible=!(page==3&&directUpdateMode);next.Enabled=page!=3&&(page!=1||acknowledged);stop.Text=T("cancel");stop.Visible=page!=4;stop.Enabled=true;AcceptButton=next;CancelButton=null;
if(page==0){var combo=new ComboBox{DropDownStyle=ComboBoxStyle.DropDownList,Width=Math.Min(D(360),GroupContentWidth)};combo.Items.AddRange(new object[]{"English","简体中文","日本語"});combo.SelectedIndex=language=="zh"?1:language=="ja"?2:0;combo.SelectedIndexChanged+=delegate{language=new[]{"en","zh","ja"}[combo.SelectedIndex];acknowledged=false;ShowPage();};Add(Group(T("language"),combo,D(70)));}
else if(page==1){Add(new RichTextBox{ReadOnly=true,Text=Notice(),DetectUrls=false,Width=ContentWidth,Height=Math.Min(D(390),Math.Max(D(100),ClientSize.Height-header.Height-D(140))),BackColor=SystemColors.Window,BorderStyle=BorderStyle.FixedSingle,ScrollBars=RichTextBoxScrollBars.Vertical});var agree=new RadioButton{Text=T("readNotice"),Checked=acknowledged,AutoSize=true,MaximumSize=new Size(ContentWidth,0)};var disagree=new RadioButton{Text=T("notReadNotice"),Checked=!acknowledged,AutoSize=true,MaximumSize=new Size(ContentWidth,0)};agree.CheckedChanged+=delegate{acknowledged=agree.Checked;next.Enabled=acknowledged;};Add(agree);Add(disagree);}
else if(page==2){LoadPrevious();var pathRow=new TableLayoutPanel{ColumnCount=maintenance?1:2,RowCount=1,Width=GroupContentWidth,Margin=Padding.Empty};pathRow.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));pathRow.RowStyles.Add(new RowStyle(SizeType.AutoSize));location=new TextBox{Text=target,Dock=DockStyle.Fill,ReadOnly=maintenance,Margin=new Padding(0,D(7),D(6),0)};pathRow.Controls.Add(location,0,0);
if(!maintenance){var browse=MakeButton(T("browse"),Browse);pathRow.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));pathRow.Controls.Add(browse,1,0);}
Add(Group(T(uninstall?"existingFolder":"folderPrompt"),pathRow,D(80)));
location.Leave+=delegate{try{ReadLocation();LoadPrevious();foreach(var id in ids)if(componentBoxes.ContainsKey(id))componentBoxes[id].Checked=choices[id];UpdateEstimate();}catch{}};
if(uninstall){
if(!HasInstallation()&&HasRetainedData())removeBody=false;
var application=Option(T("removeBody"),removeBody,GroupContentWidth);application.Enabled=HasInstallation();application.CheckedChanged+=delegate{removeBody=application.Checked;UpdateRemoveAction();};Add(Group(T("bodyGroup"),application,application.Height+D(33)));
var modules=OptionGrid(dataCatalog.Select(item=>item.titles[language]));
selectAllData=Option(T("selectAllData"),false,GroupContentWidth);selectAllData.Name="selectAllData";selectAllData.ThreeState=true;selectAllData.AutoCheck=false;selectAllData.Click+=delegate{var value=selectAllData.CheckState!=CheckState.Checked;updatingDataSelection=true;try{foreach(var check in dataBoxes.Values)check.Checked=value;}finally{updatingDataSelection=false;}SyncDataSelection();UpdateRemoveAction();};modules.Controls.Add(selectAllData,0,0);modules.SetColumnSpan(selectAllData,modules.ColumnCount);
for(int n=0;n<dataCatalog.Length;n++){var item=dataCatalog[n];var check=Option(item.titles[language],selectedData.Contains(item.id),GroupContentWidth/modules.ColumnCount);dataBoxes[item.id]=check;check.CheckedChanged+=delegate{if(check.Checked)selectedData.Add(item.id);else selectedData.Remove(item.id);if(!updatingDataSelection){SyncDataSelection();UpdateRemoveAction();}};modules.Controls.Add(check,n%modules.ColumnCount,1+n/modules.ColumnCount);}SyncDataSelection();
AddOptionsGroup(T("dataGroup"),modules);var warning=MakeLabel(T("moduleWarning"));warning.ForeColor=Color.Firebrick;Add(warning);UpdateRemoveAction();}
else{var modelGrid=OptionGrid(modelIds.Select(ModelName));
int mCell=0;
foreach(var id in modelIds){
    var check=Option(ModelName(id),choices[id],GroupContentWidth/modelGrid.ColumnCount);
    check.CheckedChanged+=delegate{choices[id]=check.Checked;UpdateEstimate();};
    componentBoxes[id]=check;
    modelGrid.Controls.Add(check,mCell%modelGrid.ColumnCount,mCell/modelGrid.ColumnCount);
    mCell++;
}
AddOptionsGroup(T("baseModelsGroup"),modelGrid);
var featGrid=OptionGrid(featureIds.Select(ModelName));
int fCell=0;
foreach(var id in featureIds){
    var check=Option(ModelName(id),choices[id],GroupContentWidth/featGrid.ColumnCount);
    check.CheckedChanged+=delegate{choices[id]=check.Checked;UpdateEstimate();};
    componentBoxes[id]=check;
    featGrid.Controls.Add(check,fCell%featGrid.ColumnCount,fCell/featGrid.ColumnCount);
    fCell++;
}
AddOptionsGroup(T("studioFeaturesGroup"),featGrid);
modeNotice=MakeLabel("");modeNotice.Visible=false;runtimeEstimate=MakeLabel("");downloadEstimate=MakeLabel("");stepText=MakeLabel("");Add(modeNotice);Add(runtimeEstimate);Add(downloadEstimate);Add(stepText);UpdateEstimate();}}
else if(page==3){bool compactProgress=uninstall||directUpdateMode;status=MakeLabel(uninstall?"":T("preparing"));detail=MakeLabel("");speed=compactProgress?null:MakeLabel("");totalDetail=compactProgress?null:MakeLabel("");progress=new ProgressBar{Width=ContentWidth,Height=D(22),Style=ProgressBarStyle.Marquee};totalProgress=compactProgress?null:new ProgressBar{Width=ContentWidth,Height=D(22),Maximum=100};Add(status);Add(detail);Add(progress);if(!compactProgress){Add(speed);Add(totalDetail);Add(totalProgress);}activity=compactProgress?null:new TextBox{ReadOnly=true,Multiline=true,Width=ContentWidth,Height=D(140),ScrollBars=ScrollBars.Vertical,BackColor=SystemColors.Window,BorderStyle=BorderStyle.FixedSingle};if(!compactProgress)Add(activity);}
else{if(!uninstall){if(!isUpgrade){Add(MakeLabel(T("attachments")));shortcut=Option(T("shortcut"),false,ContentWidth);Add(shortcut);}open=Option(T("open"),false,ContentWidth);Add(open);}}
Add(error);ResumeLayout(true);body.AutoScrollPosition=Point.Empty;
}
int ClientPort(){try{var settings=json.Deserialize<Dictionary<string,object>>(File.ReadAllText(Path.Combine(target,"client","data","settings.json")));int port=Convert.ToInt32(settings["client_port"]);if(port>0&&port<65536)return port;}catch{}return 7880;}
Dictionary<string,object> LocalRequest(string path,bool post=false,int timeout=10000){var request=(System.Net.HttpWebRequest)System.Net.WebRequest.Create("http://127.0.0.1:"+ClientPort()+path);request.Proxy=null;request.Timeout=timeout;request.ReadWriteTimeout=timeout;if(post){request.Method="POST";request.ContentType="application/json";var bytes=Encoding.UTF8.GetBytes("{}");request.ContentLength=bytes.Length;using(var stream=request.GetRequestStream())stream.Write(bytes,0,bytes.Length);}using(var response=request.GetResponse())using(var stream=response.GetResponseStream())using(var reader=new StreamReader(stream,Encoding.UTF8))return json.Deserialize<Dictionary<string,object>>(reader.ReadToEnd());}
void OpenInstalledApplication(){
 using(var identity=System.Security.Principal.WindowsIdentity.GetCurrent()){
  if(new System.Security.Principal.WindowsPrincipal(identity).IsInRole(System.Security.Principal.WindowsBuiltInRole.Administrator)){
   string vbs=Path.Combine(target,"Launch SD Studio.vbs");
   string explorer=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows),"explorer.exe");
   if(!File.Exists(vbs))throw new FileNotFoundException(T("launchFailed"),vbs);
   using(var p=Process.Start(new ProcessStartInfo(explorer,Quote(vbs)){UseShellExecute=false,WorkingDirectory=target})){
    if(p==null)throw new IOException(T("launchFailed"));
   }
   return;
  }
 }
 string pyDir=Path.Combine(target,@"comfyui\ComfyUI_windows_portable\python_embeded");
 string launcherExe=Path.Combine(pyDir,"pythonw.exe");
 if(!File.Exists(launcherExe))launcherExe=Path.Combine(pyDir,"python.exe");
 var psi=new ProcessStartInfo(launcherExe,"-I "+Quote(Path.Combine(target,"portable.py"))+" --new-window"){UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden,WorkingDirectory=target};
 using(var p=Process.Start(psi)){
  if(p==null)throw new IOException(T("launchFailed"));
 }
}
async void FinishInstallation(){busy=true;next.Enabled=false;if(open!=null&&open.Checked){error.ForeColor=InfoGreen;error.Text=T("openingApp");}try{bool makeShortcut=shortcut!=null&&shortcut.Checked,launch=open!=null&&open.Checked;await Task.Run(()=>{if(makeShortcut)StudioShortcut.Create(target,Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory));if(launch){OpenInstalledApplication();Log("OPEN_UI_REQUESTED");}});busy=false;closeAllowed=true;Close();}catch(Exception e){busy=false;next.Enabled=true;error.ForeColor=Color.Firebrick;error.Text=e.Message;Log("FINISH_ERROR "+e.Message);KeepFailureLogs();}}
List<Process> OwnedRuntimeProcesses(){var result=new List<Process>();foreach(var name in new[]{"python","pythonw"})foreach(var process in Process.GetProcessesByName(name)){try{var path=process.MainModule.FileName;if(InstallationActivity.IsOwnedImage(target,path))result.Add(process);else process.Dispose();}catch{process.Dispose();}}return result;}
void StopInstalledClient(){
 var owned=OwnedRuntimeProcesses();Log("STOP_PREFLIGHT_OWNED="+String.Join(",",owned.Select(p=>p.Id)));if(owned.Count==0)return;
 try{var status=LocalRequest("/api/status");var server=status["server"] as Dictionary<string,object>;int pid=Convert.ToInt32(server["pid"]);Log("STOP_PREFLIGHT_SERVER="+pid);if(!owned.Any(p=>p.Id==pid))throw new IOException(T("removeRunning"));
 var jobs=LocalRequest("/api/jobs");if(jobs.ContainsKey("jobs"))foreach(var item in (System.Collections.IEnumerable)jobs["jobs"]){var job=item as Dictionary<string,object>;var state=Convert.ToString(job["status"]);if(state=="running"||state=="queued")throw new IOException(T("removeBusy"));}
 var result=LocalRequest("/api/quit",true,60000);
 if(!result.ContainsKey("ok")||!Convert.ToBoolean(result["ok"]))throw new IOException(T("removeRunning"));
 Log("OWNED_CLIENT_QUIT_REQUESTED pid="+pid);
 var deadline=DateTime.UtcNow.AddSeconds(10);while(DateTime.UtcNow<deadline){if(owned.All(p=>p.HasExited))return;Thread.Sleep(200);}throw new IOException(T("removeRunning"));
 }catch(System.Net.WebException e){Log("STOP_PREFLIGHT_HTTP_ERROR="+e.Status+" "+e.Message);throw new IOException(T("removeRunning"));}finally{foreach(var process in owned)process.Dispose();}
}
void SyncDataSelection(){if(selectAllData!=null)selectAllData.CheckState=selectedData.Count==0?CheckState.Unchecked:selectedData.Count==dataCatalog.Length?CheckState.Checked:CheckState.Indeterminate;}
void UpdateRemoveAction(){if(next!=null){next.Text=T(removeBody?"removeAction":"cleanData");next.Enabled=removeBody||selectedData.Count>0;}}
void Back(){if(busy)return;if(page==3){Cleanup();workspace=null;coreComplete=false;failure="";page=2;}else page--;ShowPage();}
void Next(){try{if(page==1&&!acknowledged)return;if(page==2&&uninstall&&!removeBody&&selectedData.Count==0){error.Text=T("chooseRemoval");return;}if(page==2){ReadLocation();CheckTarget();page=3;ShowPage();Start();return;}if(page==3&&!busy){failure="";error.Text="";next.Enabled=false;Start();return;}if(page==4){FinishInstallation();return;}page++;ShowPage();}catch(Exception e){error.Text=e.Message;}}
void OperationFinished(){
    busy=false;
    if(uninstall){showRemovalSummary=true;closeAllowed=true;Close();return;}
    if(directUpdateMode){showUpdateSummary=true;closeAllowed=true;Close();return;}
    page=4;
    ShowPage();
}
void Start(){busy=true;cancel=false;back.Visible=false;stop.Enabled=!uninstall;Task.Run(delegate{try{Execute();UI(OperationFinished);}catch(Exception e){Log("ERROR "+e.Message);KeepCoreLog();failure=e.Message;KeepFailureLogs();UI(delegate{busy=false;if(e is InstallDestinationException&&!directUpdateMode){page=2;ShowPage();error.Text=e.Message;return;}status.Text=T(uninstall?"removeFailed":"failed");progress.Style=ProgressBarStyle.Continuous;error.Text=e is OperationCanceledException?T("stopped"):T(uninstall?"removeFailureHelp":"failureHelp")+" "+e.Message;next.Visible=true;next.Text=T("retry");next.Enabled=true;back.Visible=!maintenance&&!directUpdateMode;stop.Text=T("dismiss");stop.Enabled=true;});}});}
void AppendStatus(string text){if(activity==null||text==lastActivity)return;lastActivity=text;if(activity.TextLength>20000)activity.Text=activity.Text.Substring(activity.TextLength-10000);activity.AppendText(text+Environment.NewLine);}
void DownloadLine(string line){if(!line.StartsWith("{"))return;var row=json.Deserialize<Dictionary<string,object>>(line);var kind=Convert.ToString(row["event"]);if(kind=="error"){lastHelperError=Convert.ToString(row["message"]);Log("DOWNLOAD_ERROR "+lastHelperError);return;}if(kind!="transfer"&&kind!="file_done"&&kind!="runtime-progress")return;
UI(delegate{var phase=kind=="file_done"?"verified":Convert.ToString(row["phase"]);var id=Convert.ToString(row["id"]);var displayName=row.ContainsKey("name")&&!String.IsNullOrEmpty(Convert.ToString(row["name"]))?Convert.ToString(row["name"]):ModelName(id);networkActive=phase=="download";lastTransfer=DateTime.UtcNow;status.Text=T("phase_"+phase);detail.Text=displayName;progress.Style=ProgressBarStyle.Continuous;var total=kind=="file_done"?1:Convert.ToDouble(row["total"]);var bytes=kind=="file_done"?1:Convert.ToDouble(row["bytes"]);var percent=Math.Min(100,bytes*100/Math.Max(1,total));progress.Value=(int)percent;if(speed!=null)speed.Text=kind=="file_done"?T("phase_verified"):FormatBytes(bytes)+" / "+FormatBytes(total)+"  "+percent.ToString("0.0")+"%"+((phase=="download"||phase=="cache")?"  "+(Convert.ToDouble(row["speed_bps"])/1000000).ToString("0.00")+" MB/s":"");
if(totalProgress!=null&&totalDetail!=null&&row.ContainsKey("overall_total")){var complete=Convert.ToDouble(row["overall_bytes"]);var all=Convert.ToDouble(row["overall_total"]);totalProgress.Value=(int)Math.Min(100,complete*100/Math.Max(1,all));totalDetail.Text=T("totalDownload")+"  "+row["index"]+" / "+row["files"]+"  "+totalProgress.Value+"%";}if(kind=="file_done")AppendStatus(detail.Text+" - "+T("phase_verified"));});}
static string FormatBytes(double bytes){return bytes>=1073741824?(bytes/1073741824).ToString("0.00")+" GiB":(bytes/1048576).ToString("0.00")+" MiB";}
void RequestClose(){
    if(!busy){closeAllowed=true;Close();return;}
    if(uninstall){error.Text=T("removeWait");return;}
    if(confirmingCancel||cancel)return;
    confirmingCancel=true;
    try{
        var answer=ShowLocalizedDialog(this,language,T("setupTitle"),T("cancelTitle"),"",T("cancelConfirm"),true,true);
        if(answer!=DialogResult.Yes||!busy)return;
        cancel=true;
        try{if(cancelFile!=null)File.WriteAllText(cancelFile,"cancel");}
        catch(IOException e){cancel=false;error.Text=e.Message;return;}
        catch(UnauthorizedAccessException e){cancel=false;error.Text=e.Message;return;}
        stop.Enabled=false;
        error.Text=T("stopWait");
    }finally{confirmingCancel=false;}
}
    void InitWords(){
        Word("setupBusy","Another setup operation is using this folder. Wait for it to finish, then retry.","此目录已有安装或卸载操作，请等待完成后重试。","このフォルダーでは別のセットアップ処理が実行中です。完了後に再試行してください。");
        Word("language","Make it yours","选择你的语言","言語を選んで始めましょう");
        Word("languageSub","Choose a language to get started.","选择安装语言，开始配置 SD Studio。","セットアップに使用する言語を選択してください。");
        Word("options","Your creative workspace","配置创作工作区","制作環境を準備しましょう");
        Word("optionsSub","Choose where to install and which models to add.","选择安装位置及需要下载的模型。","インストール先と追加モデルを選択してください。");
        Word("progress","A little setup. A lot of possibility.","正在准备你的创作空间","制作の準備を進めています");
        Word("progressSub","Keep this window open. Downloads can resume after retry.","请保持窗口打开；重试时会保留下载断点。","この画面を開いたままお待ちください。再試行時も取得済みデータを保持します。");
        Word("done","Ready to create","准备完成，开始创作","制作を始める準備ができました");
        Word("doneSub","SD Studio is installed. Make yourself at home.","SD Studio 已安装完成。","SD Studio のインストールが完了しました。");
        Word("steps","01   Language\n02   Workspace\n03   Install\n04   Ready","01   语言\n02   工作区\n03   安装\n04   完成","01   言語\n02   制作環境\n03   インストール\n04   完了");
        Word("continue","Next","下一步","次へ");Word("back","Back","返回","戻る");Word("cancel","Cancel","取消","中止");Word("install","Install SD Studio","安装 SD Studio","インストール");Word("close","Finish","完成","完了");Word("retry","Retry","重试","再試行");
        Word("path","Installation folder","安装文件夹","インストール先");Word("included","INCLUDED","默认包含","標準構成");Word("optional","OPTIONAL DOWNLOADS","可选下载","追加ダウンロード");
        Word("core","Illustrious XL v2.0 + required tools","Illustrious XL v2.0 及必要组件","Illustrious XL v2.0 と必須ツール");
        Word("network","Models download from public HTTPS sources. No account or API key needed. About 16 GiB for the default models; up to 20 GiB extra for all options. Every file is SHA-256 checked.","模型从公开 HTTPS 地址下载，无需账号或 API key。默认模型约 16 GiB，全部可选项另需约 20 GiB；每个文件均校验 SHA-256。","モデルは公開 HTTPS から取得します。アカウントや API キーは不要です。標準で約16 GiB、追加分は最大約20 GiB。各ファイルを SHA-256 で検証します。");
        Word("preparing","Checking your workspace…","正在检查工作目录…","作業フォルダーを確認中…");Word("extract","Unpacking the installation core…","正在解包安装核心…","インストールコアを展開中…");Word("runtime","Installing app and runtime…","正在安装应用及运行环境…","アプリと実行環境をインストール中…");Word("models","Downloading models…","正在下载模型…","モデルをダウンロード中…");Word("hash","Verifying file…","正在校验文件…","ファイルを検証中…");Word("configured","Saving configuration…","正在保存配置…","設定を保存中…");
        Word("shortcut","Create a desktop shortcut","创建桌面快捷方式","デスクトップにショートカットを作成");Word("open","Open SD Studio","打开 SD Studio","SD Studio を開く");
        Word("attachments","The Android APK are in your installation folder.","安卓 APK已放入安装主文件夹。","Android APKはインストール先のフォルダーにあります。");
        Word("failed","Installation paused","安装已暂停","インストールを一時停止しました");Word("failureHelp","Check available space and your connection, then retry. Downloaded progress is kept. Diagnostic details:","请检查可用空间及网络后重试，已下载的进度会保留。诊断信息：","空き容量と接続を確認し、再試行してください。取得済みデータは保持します。診断情報：");
        Word("stopWait","Stopping safely…","正在安全停止…","安全に停止中…");
        Word("cancelTitle","Stop installation","停止安装","インストールの中断");
        Word("cancelConfirm","Stop installation? Model downloads already on disk will be kept.","要停止安装吗？已下载到磁盘的模型和下载进度将保留。","インストールを中断しますか？取得済みのモデルと進捗は保持されます。");
        Word("stopped","Installation stopped. Choose Retry to resume.","安装已停止。点击「重试」可以继续。","インストールを中断しました。「再試行」で続行できます。");
        Word("unknown","Choose a dedicated empty folder or an existing SD Studio installation.","请选择专用空文件夹或现有的 SD Studio 安装目录。","専用の空フォルダー、または既存の SD Studio インストール先を選んでください。");
        Word("downgrade","This folder contains a newer internal build. Downgrading is blocked.","此目录中的内部版本更新，已阻止降级安装。","このフォルダーには新しい内部ビルドがあります。旧版への変更はできません。");
        Word("running","Close SD Studio and its backend before upgrading this folder.","升级此目录前请先关闭 SD Studio 及其后端。","更新前に SD Studio とバックエンドを終了してください。");
        Word("space","Not enough free space. Required GiB: ","可用空间不足，所需 GiB：","空き容量が足りません。必要な GiB：");
        Word("workspace","No writable setup workspace was found. Choose a writable installation drive.","找不到可写的安装工作目录，请选择可写的安装磁盘。","書き込み可能な作業フォルダーが見つかりません。書き込み可能なドライブを選んでください。");
    }
    void InitFlowWords(){
        Word("language","Select setup language","选择安装语言","セットアップ言語");
        Word("languageSub","Choose the language used by this setup wizard.","选择此安装向导使用的语言。","セットアップで使用する言語を選択してください。");
        Word("welcome","Welcome to SD Studio Setup","欢迎使用 SD Studio 安装向导","SD Studio セットアップへようこそ");
        Word("welcomeSub","A modular setup for your own image studio.","按需选择，搭建你的本地出图工作区。","必要なものを選んで、自分の制作環境を準備しましょう。");
        Word("welcomeBody","This wizard will guide you through installation, model selection and configuration. If SD Studio is already installed, you can update, repair or uninstall it here.","本向导将引导你选择安装位置、模型和配置。已有安装时，可在这里更新、修复或卸载。","このウィザードでインストール先、モデル、設定を選択します。既存の環境の更新、修復、アンインストールも行えます。");
        Word("directory","Select destination and action","选择安装位置与操作","インストール先と操作を選択");
        Word("directorySub","Use a dedicated folder. Existing personal data is preserved.","请选择专用文件夹，已有个人数据会保留。","専用フォルダーを指定してください。既存の個人データは保持します。");
        Word("components","Select components","选择安装组件","コンポーネントを選択");
        Word("componentsSub","Choose a preset, then adjust individual model downloads.","选择预设后，可逐项调整需要下载的模型。","プリセットを選び、取得するモデルを個別に調整できます。");
        Word("tasks","Additional options","附加选项","追加オプション");
        Word("tasksSub","Review how this operation handles your existing workspace.","确认本次操作如何处理已有工作区。","既存の制作環境の扱いを確認してください。");
        Word("review","Ready to proceed","准备执行","実行内容を確認");
        Word("reviewSub","Check your choices. Nothing changes until you confirm below.","请检查所选内容，点击下方确认按钮后才会开始执行。","以下の内容を確認してください。確定ボタンを押すまで変更は行いません。");
        Word("progress","Installing SD Studio","正在安装 SD Studio","SD Studio をインストール中");
        Word("steps","01  Language\n02  Welcome\n03  Destination\n04  Components\n05  Options\n06  Review\n07  Progress\n08  Finish","01  语言\n02  欢迎\n03  安装位置\n04  组件\n05  附加选项\n06  确认\n07  进度\n08  完成","01  言語\n02  ようこそ\n03  インストール先\n04  コンポーネント\n05  オプション\n06  確認\n07  進捗\n08  完了");
        Word("detect","Check folder","检测目录","フォルダーを確認");Word("browse","Browse…","浏览…","参照…");
        Word("sourceFolder","Beside this installer","使用安装器所在位置","セットアップと同じ場所");
        Word("userFolder","User applications folder","使用用户应用文件夹","ユーザーアプリ用フォルダー");
        Word("found","SD Studio found. Internal build: ","检测到 SD Studio，内部版本：","SD Studio を検出。内部ビルド：");
        Word("newFolder","A new installation will be created here.","将在此目录创建新的安装。","ここに新しい環境をインストールします。");
        Word("action","Action","操作","操作");Word("installMode","Install","安装","インストール");
        Word("repair","Update / repair / change components","更新 / 修复 / 调整组件","更新 / 修復 / コンポーネント変更");
        Word("uninstall","Uninstall SD Studio","卸载 SD Studio","SD Studio をアンインストール");
        Word("removeProgress","Uninstalling SD Studio","正在卸载 SD Studio","SD Studio をアンインストール中");
        Word("removeDone","SD Studio has been uninstalled","SD Studio 已卸载","SD Studio をアンインストールしました");
        Word("removeDoneSub","Your downloaded models and personal workspace have been kept.","已保留下载的模型和个人工作区。","取得済みモデルと個人データは保持されています。");
        Word("removeConfirm","Application and runtime files will be removed. Models, personal LoRAs, gallery, settings and custom tags will be kept. A matching desktop shortcut will be removed.","将移除应用和运行组件，保留模型、个人 LoRA、图库、设置和自定义词库；指向此安装的桌面快捷方式会移除。","アプリと実行環境を削除します。モデル、個人 LoRA、ギャラリー、設定、カスタムタグは保持します。この環境へのデスクトップショートカットは削除します。");
        Word("removeMissing","A recognized installation and its uninstaller are required.","需要可识别的 SD Studio 安装及其卸载程序。","認識可能な SD Studio の環境とアンインストーラーが必要です。");
        Word("removeWait","Removal is in progress. Please wait until it finishes.","正在卸载，请等待完成后关闭窗口。","削除中です。完了してから閉じてください。");
        Word("preserve","Preserve personal workspace and downloaded models","保留个人工作区及已下载模型","個人データと取得済みモデルを保持");
        Word("remember","Remember component choices for the next update","记住组件选择，供下次更新恢复","次回の更新用にコンポーネントの選択を記憶");
        Word("shortcutLater","Desktop shortcut and launch choices are offered after installation.","安装完成后会询问是否创建桌面快捷方式及启动应用。","インストール完了後に、ショートカットの作成とアプリの起動を選択できます。");
        Word("keepModels","Existing models will stay in place. Unchecked options are not downloaded or removed.","已有模型会保留，未勾选项不会下载，也不会删除已有文件。","既存のモデルは保持します。未選択の項目は取得も削除も行いません。");
        Word("preset","Component preset","组件预设","コンポーネントのプリセット");
        Word("essential","Essential · Illustrious only","基础配置 · 仅 ill 底模","基本構成 · ill のみ");
        Word("all","All listed models","全部列出的模型","すべてのモデル");
        Word("previous","Previous selection","上次的选择","前回の選択");Word("custom","Custom selection","自定义选择","カスタム選択");
        Word("appGroup","Application and runtime (required)","应用与运行环境（必选）","アプリと実行環境（必須）");

        Word("toolsGroup","Auxiliary weights (required)","辅助权重（必选）","補助モデル（必須）");
        Word("toolsDescription","ControlNet, ADetailer and upscaling weights needed by the included features. Exact versions are SHA-256 checked.","包含现有功能所需的 ControlNet、ADetailer 和放大器权重，按指定版本校验 SHA-256。","機能に必要な ControlNet、ADetailer、拡大用の重みです。指定版の SHA-256 を検証します。");
        Word("coreDescription","SD Studio, the local ComfyUI backend, Python runtime, Android APK. Images are generated on your own NVIDIA GPU.","包含 SD Studio、本地 ComfyUI 后端、Python 环境、安卓 APK，使用本机 NVIDIA 显卡出图。","SD Studio、ローカル ComfyUI、Python、Android APKを含みます。生成にはご自身の NVIDIA GPU を使用します。");
        Word("modelDescription","Public HTTPS download. No account or personal API key is required. The exact file is checked with SHA-256 before use.","通过公开 HTTPS 下载，无需账号或个人 API key，使用前按指定文件的 SHA-256 校验。","公開 HTTPS から取得します。アカウントや個人 API キーは不要です。使用前に指定ファイルの SHA-256 を検証します。");
        Word("runtimeNeedDownload","Runtime (required): ComfyUI Portable online download ","运行环境（必装）：ComfyUI 便携版，在线下载 ","実行環境（必須）：ComfyUI ポータブル版（オンライン取得） ");Word("runtimePresent","Runtime: existing ComfyUI detected (skip download)","运行环境：已检测到 ComfyUI（跳过下载）","実行環境：既存の ComfyUI を検出（取得不要）");Word("estimated","Estimated model download: ","预计模型下载量：","モデル取得量の目安：");
        Word("requiredBadge","REQUIRED","必选","必須");Word("description","Component details","组件说明","コンポーネントの説明");
        Word("openFolder","Open installation folder","打开安装文件夹","インストール先を開く");
        Word("version","Public version / internal build","公开版本 / 内部版本","公開版 / 内部ビルド");
    }
    void InitRevisionWords(){
        Word("folderPrompt","Select the folder where you want to install SD Studio.","请选择 SD Studio 的安装位置。","SD Studio のインストール先を選択してください。");
        Word("diskRequired","Required disk space: ","所需磁盘空间：","必要なディスク容量：");
        Word("directory","Select destination location","选择安装位置","インストール先の指定");
        Word("directorySub","Where should SD Studio be installed?","你想将 SD Studio 安装在哪里？","SD Studio のインストール先を指定してください。");
        Word("path","Click Install to continue, or Browse to choose a different folder.","选择 SD Studio 的安装位置，然后点击安装。需要更换文件夹时，请点击“浏览”。","インストール先を確認してください。変更するには「参照」をクリックします。");
        Word("setupTitle","Setup - SD Studio 1.0.10","安装 - SD Studio 1.0.10","セットアップ - SD Studio 1.0.10");
        Word("notice","Release notice and third-party licenses","许可与发布声明","公開に関する説明と第三者ライセンス");
        Word("noticeSub","Please read the following information before continuing.","继续前请阅读以下说明。","続ける前に以下の説明をお読みください。");
        Word("readNotice","I have read this notice","我已阅读此声明","この説明を読みました");Word("notReadNotice","I have not read this notice","我尚未阅读此声明","まだ読んでいません");
        Word("baseModelsGroup","Base models (optional)","底模（可选）","ベースモデル（任意）");
        Word("studioFeaturesGroup","Studio feature components (optional)","出图台功能组件（可选）","スタジオ機能コンポーネント（任意）");
        Word("feat-controlnet-sdxl","Reference control · SDXL (ControlNet)","参考图控制 · SDXL（ControlNet）","参照制御・SDXL（ControlNet）");
        Word("feat-controlnet-anima","Reference control · Anima (ControlNet)","参考图控制 · Anima（ControlNet）","参照制御・Anima（ControlNet）");
        Word("feat-upscale","High-res upscale & detail refinement","高清放大与细节补正","高画質化・ディテール補正");
        Word("feat-detailer","Auto face & hand refinement (ADetailer)","自动面部与手部精修（ADetailer）","顔・手の自動補正（ADetailer）");
        Word("totalDownload","Overall progress","总进度","全体の進捗");
        Word("phase_connecting","Connecting…","正在连接…","接続中…");Word("phase_download","Downloading…","正在下载…","取得中…");Word("phase_cache","Copying verified local cache…","正在复制本地缓存…","ローカルキャッシュをコピー中…");
        Word("phase_verify","Verifying SHA-256…","正在校验 SHA-256…","SHA-256 を検証中…");Word("phase_verify_cache","Checking local cache…","正在校验本地缓存…","ローカルキャッシュを検証中…");Word("phase_retry","Waiting to retry…","等待重试…","再試行を待機中…");Word("phase_verified","Verified","校验完成","検証済み");
    }
    string NativeUninstaller(){
        var folder=Path.Combine(target,"installer");if(!Directory.Exists(folder))return null;
        return Directory.EnumerateFiles(folder,"unins*.dat").Where(f=>System.Text.RegularExpressions.Regex.IsMatch(Path.GetFileName(f),@"^unins[0-9]{3}\.dat$")).OrderByDescending(File.GetLastWriteTimeUtc).Select(f=>Path.ChangeExtension(f,".exe")).FirstOrDefault(File.Exists);
    }
    bool IsInstalledOrRetained(string path){
        return HasInstallationAt(path)||HasRetainedDataAt(path)||OwnsCreatedRoot(path);
    }
    bool OwnsCreatedRoot(string path){
        try{
            var marker=Path.Combine(path,CreatedRootMarker);
            return (File.GetAttributes(marker)&FileAttributes.ReparsePoint)==0&&
                File.ReadAllText(marker).Trim().Equals(path.TrimEnd(Path.DirectorySeparatorChar),StringComparison.OrdinalIgnoreCase);
        }catch(IOException){return false;}catch(UnauthorizedAccessException){return false;}
    }
    bool HasInstallation(){return HasInstallationAt(target);}
    static bool HasInstallationAt(string path){try{return File.ReadAllText(Path.Combine(Path.GetFullPath(path),"installed-product.txt")).Trim()=="sd-studio";}catch{return false;}}
    bool HasRetainedData(){return HasRetainedDataAt(target);}
    bool HasRetainedDataAt(string root){
        try{
            // The uninstall credential identifies this directory; extra user files are outside the cleanup module and must not lose the identity of retained data, while actual deletion still obeys the module manifest and Owned-Path boundary.
            var receiptPath=Path.Combine(root,"retained-data.json");
            if(File.Exists(receiptPath)){
                var receipt=json.Deserialize<Dictionary<string,object>>(File.ReadAllText(receiptPath));
                return Convert.ToString(receipt["product"])=="sd-studio"
                    &&String.Equals(Path.GetFullPath(Convert.ToString(receipt["root"])),root,StringComparison.OrdinalIgnoreCase);
            }
            var data=Path.Combine(root,"client","data");
            var state=json.Deserialize<Dictionary<string,object>>(File.ReadAllText(Path.Combine(data,"bundle-state.json")));
            var settings=json.Deserialize<Dictionary<string,object>>(File.ReadAllText(Path.Combine(data,"settings.json")));
            return String.Equals(Path.GetFullPath(Convert.ToString(state["root"])),root,StringComparison.OrdinalIgnoreCase)
                &&String.Equals(Path.GetFullPath(Convert.ToString(settings["webui_dir"])),Path.Combine(root,"backend"),StringComparison.OrdinalIgnoreCase)
                &&Directory.EnumerateFileSystemEntries(root).All(p=>new[]{"backend","client","cache","comfyui"}.Contains(Path.GetFileName(p),StringComparer.OrdinalIgnoreCase));
        }catch{return false;}
    }
    string ExistingBuild(){try{return File.ReadAllText(Path.Combine(target,"installed-build.txt")).Trim();}catch{return "—";}}
    void LoadPrevious(){
        var normalized=Path.GetFullPath(target);if(String.Equals(selectionRoot,normalized,StringComparison.OrdinalIgnoreCase))return;
        selectionRoot=normalized;foreach(var id in ids){choices[id]=false;previousChoices[id]=false;}
        try{
            var settings=json.Deserialize<Dictionary<string,object>>(File.ReadAllText(Path.Combine(target,"installer","install-options.json")));
            if(Convert.ToString(settings["product"])!="sd-studio")throw new InvalidDataException();
            foreach(var value in (System.Collections.IEnumerable)settings["components"]){
                var id=Convert.ToString(value);
                if(choices.ContainsKey(id))previousChoices[id]=choices[id]=true;
                else if(id=="aux-6"||id=="aux-7"||id=="aux-8"||id=="aux-9")previousChoices["feat-controlnet-sdxl"]=choices["feat-controlnet-sdxl"]=true;
                else if(id=="anima-depth"||id=="anima-pose"||id=="anima-lineart")previousChoices["feat-controlnet-anima"]=choices["feat-controlnet-anima"]=true;
                else if(id=="aux-10")previousChoices["feat-upscale"]=choices["feat-upscale"]=true;
                else if(id=="bundled-face_yolov8n"||id=="bundled-hand_yolov8n")previousChoices["feat-detailer"]=choices["feat-detailer"]=true;
            }
        }catch{
            foreach(var model in package.components??new ModelChoice[0]){
                if(!File.Exists(Path.Combine(target,model.path.Replace('/',Path.DirectorySeparatorChar))))continue;
                if(choices.ContainsKey(model.id))previousChoices[model.id]=choices[model.id]=true;
                foreach(var fid in model.selected_with??new string[0])if(choices.ContainsKey(fid))previousChoices[fid]=choices[fid]=true;
            }
        }
        if(args.ContainsKey("COMPONENTS")){foreach(var id in ids)choices[id]=args["COMPONENTS"].Split(',').Contains(id);}
    }
    string ModelName(string id){var label=T(id);if(label!=id)return label;var model=(package.components??new ModelChoice[0]).FirstOrDefault(m=>m.id==id);return model==null?id:model.name;}
    bool NeedsComfyUIDownload(){
        if(comfyuiRuntime==null||String.IsNullOrWhiteSpace(target))return false;
        var py=Path.Combine(target,comfyuiRuntime.python_relative.Replace('/',Path.DirectorySeparatorChar));
        var main=Path.Combine(target,comfyuiRuntime.main_relative.Replace('/',Path.DirectorySeparatorChar));
        return !File.Exists(py)||!File.Exists(main);
    }
    long EstimatedComfyUIDownload(){
        return NeedsComfyUIDownload()?comfyuiRuntime.size:0;
    }
    long EstimatedModelDownload(){
        long bytes=0;
        foreach(var model in package.components??new ModelChoice[0]){
            if(model.embedded||(!model.required&&(!choices.ContainsKey(model.id)||!choices[model.id])&&!(model.selected_with??new string[0]).Any(id=>choices.ContainsKey(id)&&choices[id])))continue;
            if(model.files!=null&&model.files.Length>0){if(!model.files.All(f=>{var p=new FileInfo(Path.Combine(target,f.path.Replace('/',Path.DirectorySeparatorChar)));return p.Exists&&p.Length==f.size;}))bytes+=model.size;continue;}
            var file=new FileInfo(Path.Combine(target,model.path.Replace('/',Path.DirectorySeparatorChar)));if(!file.Exists||file.Length!=model.size)bytes+=model.size;
        }return bytes;
    }
    long EstimatedDownload(){
        return EstimatedComfyUIDownload()+EstimatedModelDownload();
    }
    void Execute(){using(var operation=TargetOperationLock.Acquire(target,T("setupBusy"))){if(uninstall)Uninstall();else{LoadPrevious();if(quiet&&args.ContainsKey("COMPONENTS")){var selected=new HashSet<string>(args["COMPONENTS"].Split(new[]{','},StringSplitOptions.RemoveEmptyEntries));if(selected.Any(id=>!choices.ContainsKey(id)))throw new ArgumentException(T("unknownComponent"));foreach(var id in ids)choices[id]=selected.Contains(id);}Install();}}}
    void UI(Action action){if(quiet)return;if(IsDisposed)return;if(InvokeRequired)Invoke(action);else action();}
    void Report(string key,string text,double percent){networkActive=false;Log(key+" "+text);UI(delegate{status.Text=uninstall?"":T(key);detail.Text=text;progress.Style=percent<0?ProgressBarStyle.Marquee:ProgressBarStyle.Continuous;if(percent>=0)progress.Value=(int)Math.Max(0,Math.Min(100,percent));if(!uninstall)AppendStatus(T(key)+" "+text);});}
    void Log(string text){if(logPath==null)return;lock(logLock){Directory.CreateDirectory(Path.GetDirectoryName(logPath));File.AppendAllText(logPath,DateTime.UtcNow.ToString("o")+" "+text+Environment.NewLine,new UTF8Encoding(false));}}
    static string Quote(string s){if(s.Contains("\"")||s.Contains("\r")||s.Contains("\n"))throw new ArgumentException("Invalid path");return "\""+s.TrimEnd('\\')+"\"";}
    // PE32+ certificate directory points to a file offset, not an RVA.
    // Locate the package only. Authenticode trust is checked independently.
    static long PackageEnd(BinaryReader reader) {
        var f = reader.BaseStream;
        if (f.Length < 256) throw new InvalidDataException("Incomplete installer");
        f.Position = 60;
        long pe = reader.ReadUInt32();
        if (pe < 64 || pe > f.Length - 168) throw new InvalidDataException("Invalid PE header");
        f.Position = pe;
        if (reader.ReadUInt32() != 0x4550) throw new InvalidDataException("Invalid PE signature");
        f.Position = pe + 24;
        if (reader.ReadUInt16() != 0x20b) throw new InvalidDataException("Expected PE32+");
        f.Position = pe + 24 + 112 + 4 * 8;
        long offset = reader.ReadUInt32(), size = reader.ReadUInt32();
        if (offset == 0 && size == 0) return f.Length;
        if (offset < 1024 || offset % 8 != 0 || size < 8 || offset + size != f.Length)
            throw new InvalidDataException("Invalid certificate table");
        return offset;
    }

    static Package ReadPackageFile(string file){
        using(var f=File.OpenRead(file))using(var reader=new BinaryReader(f)){
            long footer = PackageEnd(reader) - 80;
            f.Position = footer;
            if (Encoding.ASCII.GetString(reader.ReadBytes(8)) != "SDSTUD01")
                throw new InvalidDataException("Incomplete installer footer");
            long offset = reader.ReadInt64();
            int length = reader.ReadInt32();
            if (length < 2 || length > 1048576 || offset < 0 || offset != footer - length)
                throw new InvalidDataException("Invalid installer manifest");
            f.Position = offset;
            var p = new JavaScriptSerializer().Deserialize<Package>(Encoding.UTF8.GetString(reader.ReadBytes(length)));
            if(p.core_offset<1024||p.core_length<=0||p.core_offset+p.core_length!=offset||p.core_sha256.Length!=64)throw new InvalidDataException("Invalid installer payload");return p;
        }
    }
    void CheckTarget(bool checkSpace=true){
        target=Path.GetFullPath(target);if(target==Path.GetPathRoot(target)||target.Length>120||target.Contains("\"")||File.Exists(target))throw new InvalidOperationException(T("unknown"));
        if(Directory.Exists(target)){
            if((File.GetAttributes(target)&FileAttributes.ReparsePoint)!=0)throw new InvalidOperationException(T("unknown"));
            string product=Path.Combine(target,"installed-product.txt"),build=Path.Combine(target,"installed-build.txt");
            if(File.Exists(product)&&File.ReadAllText(product).Trim()!="sd-studio")throw new InvalidOperationException(T("unknown"));
            if(Directory.EnumerateFileSystemEntries(target).Any()&&!File.Exists(build)&&!File.Exists(Path.Combine(target,"client","client_version.py"))&&!File.Exists(Path.Combine(target,IncompleteMarker))&&!HasRetainedData()&&!OwnsCreatedRoot(target))throw new InvalidOperationException(T("unknown"));
            string existingVer;
            int cmp=CompareInstalledBuild(out existingVer);
            bool hasExisting=(cmp!=int.MinValue);
            if(!uninstall&&hasExisting&&cmp>0)throw new InvalidOperationException(T("downgrade"));
            if(!uninstall&&hasExisting&&cmp==0&&!File.Exists(Path.Combine(target,IncompleteMarker)))throw new InvalidOperationException(T("sameVersion"));
            isUpgrade=!uninstall&&(hasExisting&&cmp<0);
            if(!uninstall||!removeBody)CheckInstallationProcesses();
        }
        if(uninstall){if((removeBody&&(!HasInstallation()||NativeUninstaller()==null))||(!removeBody&&!HasInstallation()&&!HasRetainedData()))throw new InvalidOperationException(T("removeMissing"));return;}
        bool spaceShort=false;double freeGiB=0,neededGiB=0;string driveLabel="";
        if(checkSpace){
            long downloadBytes=EstimatedDownload();
            long requiredBytes=RequiredDiskBytes(downloadBytes);
            neededGiB=RequiredDiskGiB(downloadBytes);
            var drive=new DriveInfo(Path.GetPathRoot(target));
            driveLabel=drive.Name.TrimEnd('\\');
            freeGiB=drive.AvailableFreeSpace/1073741824.0;
            spaceShort=drive.AvailableFreeSpace<requiredBytes;
        }
        Exception writeCause=null;
        try{CheckInstallDestination();}
        catch(InstallDestinationException ex){writeCause=ex;}
        if(spaceShort&&writeCause!=null)throw new InstallDestinationException(FormatSpaceAndWriteError(driveLabel,neededGiB,freeGiB),writeCause);
        if(spaceShort)throw new InvalidOperationException(FormatSpaceError(driveLabel,neededGiB,freeGiB));
        if(writeCause!=null)throw writeCause;
    }
    static bool IsProtectedSystemLocation(string fullTarget){
        try{
            string sysDrive=Path.GetPathRoot(Environment.SystemDirectory)??@"C:\";
            string parent=Path.GetDirectoryName(fullTarget.TrimEnd('\\','/'))??"";
            if(String.Equals(parent.TrimEnd('\\','/')+"\\",sysDrive,StringComparison.OrdinalIgnoreCase))return true;
            foreach(var special in new[]{Environment.SpecialFolder.ProgramFiles,Environment.SpecialFolder.ProgramFilesX86,Environment.SpecialFolder.Windows}){
                string p=Environment.GetFolderPath(special);
                if(!String.IsNullOrEmpty(p)&&(String.Equals(fullTarget,p,StringComparison.OrdinalIgnoreCase)||fullTarget.StartsWith(p.TrimEnd('\\')+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase)))return true;
            }
        }catch{}
        return false;
    }
    string FormatSpaceError(string driveLabel,double neededGiB,double freeGiB){
        if(language=="zh")return driveLabel+" 盘可用空间不足：至少需要 "+neededGiB+" GiB，当前仅剩 "+freeGiB.ToString("0.0")+" GiB。请清理空间或点击「浏览…」选择其他磁盘。";
        if(language=="ja")return driveLabel+" ドライブの空き容量が不足しています：最低 "+neededGiB+" GiB 必要ですが、現在は "+freeGiB.ToString("0.0")+" GiB しかありません。空き容量を増やすか「参照…」から別のドライブを選択してください。";
        return "Not enough free space on "+driveLabel+" — at least "+neededGiB+" GiB is required, but only "+freeGiB.ToString("0.0")+" GiB is available. Free up space or click Browse to choose another drive.";
    }
    string FormatWriteError(){
        if(IsProtectedSystemLocation(target)){
            if(language=="zh")return "写入被阻止：系统策略或安全软件拦截了对受保护位置（"+target+"）的写入。请允许安全软件放行，或点击「浏览…」改选其他磁盘（如 D:\\SD Studio）。";
            if(language=="ja")return "書き込みがブロックされました：システムポリシーまたはセキュリティソフトにより保護領域（"+target+"）への書き込みが制限されています。セキュリティソフトで許可するか、「参照…」から別のドライブを選択してください。";
            return "Write blocked: Windows policy or security software blocked writing to this protected location ("+target+"). Allow it in your security software or click Browse to choose another drive.";
        }
        if(language=="zh")return "权限不足：当前无法写入「"+target+"」（访问被拒绝）。请检查安全软件拦截或目录权限，或选择其他可写目录后重试。";
        if(language=="ja")return "権限不足：「"+target+"」に書き込めません（アクセス拒否）。セキュリティソフトやフォルダー権限を確認するか、別のフォルダーを選択してください。";
        return "Permission denied: Cannot write to \""+target+"\" (access denied). Check security software or folder permissions, or choose another writable folder.";
    }
    string FormatSpaceAndWriteError(string driveLabel,double neededGiB,double freeGiB){
        bool sysProtected=IsProtectedSystemLocation(target);
        if(language=="zh")return "无法安装到 "+target+"（同时存在空间不足与写入受限）：\r\n1) "+driveLabel+" 盘可用空间不足：至少需要 "+neededGiB+" GiB，当前仅剩 "+freeGiB.ToString("0.0")+" GiB；\r\n2) "+(sysProtected?"系统策略或安全软件拦截了对该受保护位置的写入。":"当前无法写入该目录（访问被拒绝）。")+"\r\n请点击「浏览…」改选空间充足且可写的其他磁盘（如 D:\\SD Studio）。";
        if(language=="ja")return target+" にインストールできません（容量不足と書き込み制限の両方があります）：\r\n1) "+driveLabel+" ドライブの空き容量不足：最低 "+neededGiB+" GiB 必要ですが、現在は "+freeGiB.ToString("0.0")+" GiB です；\r\n2) "+(sysProtected?"システムポリシーまたはセキュリティソフトにより保護領域への書き込みがブロックされています。":"このフォルダーへの書き込み権限がありません。")+"\r\n「参照…」から十分な空き容量のある別ドライブを選択してください。";
        return "Cannot install to "+target+" (both disk space and write access issues):\r\n1) Not enough free space on "+driveLabel+": needs "+neededGiB+" GiB, only "+freeGiB.ToString("0.0")+" GiB available;\r\n2) "+(sysProtected?"Windows policy or security software blocked writes to this protected location.":"Write access to this folder was denied.")+"\r\nClick Browse to choose another writable drive with enough space.";
    }
    InstallDestinationException DestinationError(Exception cause){
        return new InstallDestinationException(FormatWriteError(),cause);
    }
    void CheckInstallDestination(){
        try{
            var directory=new DirectoryInfo(target);
            while(!directory.Exists&&directory.Parent!=null)directory=directory.Parent;
            string probeDirectory=null;
            if(!Directory.Exists(target)){
                probeDirectory=Path.Combine(directory.FullName,".sd-studio-check-"+Guid.NewGuid().ToString("N"));
                Directory.CreateDirectory(probeDirectory);
            }
            string probe=Path.Combine(probeDirectory??directory.FullName,".sd-studio-check-"+Guid.NewGuid().ToString("N")+".tmp");
            try{
                using(var stream=new FileStream(probe,FileMode.CreateNew,FileAccess.Write,FileShare.None,4096)){
                    stream.WriteByte(1);
                    stream.Flush(true);
                }
            }
            finally{
                for(int attempt=0;attempt<6;attempt++){
                    try{if(File.Exists(probe))File.Delete(probe);break;}
                    catch(IOException){Thread.Sleep(50);}
                    catch(UnauthorizedAccessException){Thread.Sleep(50);}
                }
                if(probeDirectory!=null){
                    for(int attempt=0;attempt<6;attempt++){
                        try{if(Directory.Exists(probeDirectory))Directory.Delete(probeDirectory,true);break;}
                        catch(IOException){Thread.Sleep(50);}
                        catch(UnauthorizedAccessException){Thread.Sleep(50);}
                    }
                }
            }
            if(!Directory.Exists(target))return;
            var marker=Path.Combine(target,IncompleteMarker);
            if(Directory.Exists(marker))throw new UnauthorizedAccessException(marker);
            if(File.Exists(marker)){
                if((File.GetAttributes(marker)&FileAttributes.ReparsePoint)!=0)throw new UnauthorizedAccessException(marker);
                using(File.Open(marker,FileMode.Open,FileAccess.Write,FileShare.None)){}
            }
        }catch(UnauthorizedAccessException e){throw DestinationError(e);}
        catch(System.Security.SecurityException e){throw DestinationError(e);}
    }
    void PrepareInstallRoot(){
        if(!Directory.Exists(target)){
            Directory.CreateDirectory(Path.GetDirectoryName(target));
            if(CreateDirectory(target,IntPtr.Zero)){
                EnsureNormalDirectoryIntegrity(target);
                var marker=Path.Combine(target,CreatedRootMarker);
                using(var stream=new FileStream(marker,FileMode.CreateNew,FileAccess.Write))
                using(var writer=new StreamWriter(stream,new UTF8Encoding(false)))writer.Write(target.TrimEnd(Path.DirectorySeparatorChar));
            }else{
                int code=Marshal.GetLastWin32Error();
                if(code!=183||!Directory.Exists(target)){
                    var error=new Win32Exception(code);
                    if(code==5)throw DestinationError(error);
                    throw error;
                }
                EnsureNormalDirectoryIntegrity(target);
            }
        }else{
            EnsureNormalDirectoryIntegrity(target);
        }
    }
    void CheckInstallationProcesses(){
        var message=T(uninstall?"removeRunning":"running");
        if(InstallationActivity.RunningFrom(target).Length>0)throw new InvalidOperationException(message);
        foreach(var name in new[]{"client.pid","webui.pid"}){
            var path=Path.Combine(target,"client","data","logs",name);int pid;if(!File.Exists(path)||!int.TryParse(File.ReadAllText(path).Trim(),out pid))continue;
            bool owns=false;try{using(var process=Process.GetProcessById(pid))owns=InstallationActivity.IsOwnedImage(target,process.MainModule.FileName);}catch(ArgumentException){}catch(InvalidOperationException){}catch(Win32Exception){owns=true;}if(owns)throw new InvalidOperationException(message);
        }
    }
    string Workspace(){
        var candidates=new[]{Path.GetDirectoryName(Path.GetFullPath(target)),Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"SD-Studio","SetupCache"),Path.GetDirectoryName(exe),Environment.GetEnvironmentVariable("TEMP")};
        foreach(var folder in candidates){string candidate=null;try{if(String.IsNullOrWhiteSpace(folder))continue;candidate=Path.Combine(folder,".sd-studio-setup-"+Guid.NewGuid().ToString("N"));Directory.CreateDirectory(candidate);EnsureNormalDirectoryIntegrity(candidate);var probe=Path.Combine(candidate,"write-test");using(var f=new FileStream(probe,FileMode.CreateNew,FileAccess.Write,FileShare.None)){f.WriteByte(1);f.Flush(true);}File.Delete(probe);return candidate;}catch(IOException){}catch(UnauthorizedAccessException){}catch(ArgumentException){}try{if(candidate!=null&&Directory.Exists(candidate)&&!Directory.EnumerateFileSystemEntries(candidate).Any())Directory.Delete(candidate);}catch{}}
        throw new IOException(T("workspace"));
    }
    void Install(){
        if(maintenance)throw new InvalidOperationException(T("uninstallOnly"));CheckTarget();
        try{
            PrepareInstallRoot();
            File.WriteAllText(Path.Combine(target,IncompleteMarker),"Retry this installer to finish setup.",new UTF8Encoding(false));
        }catch(UnauthorizedAccessException e){throw DestinationError(e);}
        if(workspace==null)workspace=Workspace();cancelFile=Path.Combine(workspace,"cancel");if(File.Exists(cancelFile))File.Delete(cancelFile);
        if(logPath==null)logPath=Path.Combine(workspace,"setup.log");Log("BEGIN "+package.build_version+" SETUP="+package.installer_revision+" TEMP="+workspace);
        if(!coreComplete){
            Report("extract","",0);var core=Path.Combine(workspace,"SD-Studio-Core.exe");
            using(var input=File.OpenRead(exe))using(var output=File.Create(core))using(var hash=SHA256.Create()){
                input.Position=package.core_offset;var buffer=new byte[4*1024*1024];long left=package.core_length;long last=Environment.TickCount;
                while(left>0){if(cancel)throw new OperationCanceledException(T("stopWait"));int n=input.Read(buffer,0,(int)Math.Min(buffer.Length,left));if(n==0)throw new EndOfStreamException();output.Write(buffer,0,n);hash.TransformBlock(buffer,0,n,null,0);left-=n;if(Environment.TickCount-last>=200){Report("extract",((package.core_length-left)/1048576)+" MiB",(package.core_length-left)*100.0/package.core_length);last=Environment.TickCount;}}
                hash.TransformFinalBlock(new byte[0],0,0);if(BitConverter.ToString(hash.Hash).Replace("-","").ToLowerInvariant()!=package.core_sha256)throw new InvalidDataException(T("shaMismatch"));
            }
            Report("runtime","",-1);
            var coreComponents=new List<string>{"core"};
            if(choices["feat-upscale"])coreComponents.Add("upscale_builtin");
            if(choices["feat-detailer"]){coreComponents.Add("face_detector");coreComponents.Add("hand_detector");}
            int code=Run(core,"/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /COREONLY=1 /COMPONENTS="+Quote(String.Join(",",coreComponents))+" /LANG="+language+" /DIR="+Quote(target)+" /LOG="+Quote(Path.Combine(workspace,"core.log")),null);
            Log("CORE_EXIT="+code);KeepCoreLog();if(code!=0)throw new IOException(T("coreInstallerExit")+code+(language=="ja"?"）":""));coreComplete=true;File.Delete(core);
            try{
                Directory.CreateDirectory(Path.Combine(target,"installer"));
                var initialSelected=new List<string>{"core"};initialSelected.AddRange(ids.Where(id=>choices[id]));
                File.WriteAllText(Path.Combine(target,"installer","install-options.json"),json.Serialize(new{schema=1,product="sd-studio",language=language,installer_revision=package.installer_revision,components=initialSelected}),new UTF8Encoding(false));
            }catch{}
        }
        if(cancel)throw new OperationCanceledException(T("stopWait"));
        EnsureComfyUIRuntime();
        if(cancel)throw new OperationCanceledException(T("stopWait"));Report(EstimatedDownload()>0?"models":"hash","",-1);RunPython("install",DownloadLine);File.Delete(Path.Combine(target,"SD-Studio-Tag-Reference-1.0-Beta.xlsx"));
        var selected=new List<string>{"core"};selected.AddRange(ids.Where(id=>choices[id]));
        File.WriteAllText(Path.Combine(target,"installer","install-options.json"),json.Serialize(new{schema=1,product="sd-studio",language=language,installer_revision=package.installer_revision,components=selected}),new UTF8Encoding(false));
        RetireLegacyUninstaller();
        SaveInstallRegistry(target);
        File.Delete(Path.Combine(target,IncompleteMarker));Log("COMPLETE");
        if(File.Exists(logPath)&&logPath.StartsWith(workspace+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase)){Directory.CreateDirectory(Path.Combine(target,"installer"));File.Copy(logPath,Path.Combine(target,"installer","setup.log"),true);logPath=Path.Combine(target,"installer","setup.log");}
    }
    void RetireLegacyUninstaller(){
        var folder=Path.Combine(target,"installer");
        var legacy=Path.Combine(folder,"Uninstall.exe");
        try{
            if(File.Exists(legacy)&&(File.GetAttributes(folder)&FileAttributes.ReparsePoint)==0&&
               (File.GetAttributes(legacy)&FileAttributes.ReparsePoint)==0&&ReadPackageFile(legacy).maintenance)File.Delete(legacy);
        }catch(IOException e){Log("LEGACY_UNINSTALL_NOTE "+e.Message);}
        catch(InvalidDataException e){Log("LEGACY_UNINSTALL_NOTE "+e.Message);}
        catch(UnauthorizedAccessException e){Log("LEGACY_UNINSTALL_NOTE "+e.Message);}
        catch(ArgumentException e){Log("LEGACY_UNINSTALL_NOTE "+e.Message);}
    }
    void ExtractEmbeddedBinary(string name,string dest){
        using(var s=Assembly.GetExecutingAssembly().GetManifestResourceStream(name)){
            if(s==null)throw new InvalidDataException("Missing embedded resource: "+name);
            Directory.CreateDirectory(Path.GetDirectoryName(dest));
            using(var fs=File.Create(dest))s.CopyTo(fs);
        }
    }
    string ComputeFileSha256(string filePath){
        using(var sha=SHA256.Create())using(var fs=File.OpenRead(filePath)){
            var buf=new byte[1024*1024];int n;
            while((n=fs.Read(buf,0,buf.Length))>0){if(cancel)throw new OperationCanceledException(T("stopWait"));sha.TransformBlock(buf,0,n,null,0);}
            sha.TransformFinalBlock(new byte[0],0,0);
            return BitConverter.ToString(sha.Hash).Replace("-","").ToLowerInvariant();
        }
    }
    void EnsureComfyUIRuntime(){
        if(!NeedsComfyUIDownload()){Log("COMFYUI_PRESENT");return;}
        ServicePointManager.SecurityProtocol=(SecurityProtocolType)3072|SecurityProtocolType.Tls12;
        var dlDir=Path.Combine(target,"installer",".downloads","runtime");Directory.CreateDirectory(dlDir);
        var archive=Path.Combine(dlDir,comfyuiRuntime.archive_name);
        var part=archive+".part";
        bool ready=File.Exists(archive)&&new FileInfo(archive).Length==comfyuiRuntime.size;
        if(ready){
            Report("phase_comfyui_verify",comfyuiRuntime.name,-1);
            if(ComputeFileSha256(archive)!=comfyuiRuntime.sha256.ToLowerInvariant()){File.Delete(archive);ready=false;}
        }
        if(!ready){
            Exception lastErr=null;
            foreach(var url in comfyuiRuntime.urls??new string[0]){
                if(cancel)throw new OperationCanceledException(T("stopWait"));
                try{
                    long existing=File.Exists(part)?new FileInfo(part).Length:0;
                    if(existing>comfyuiRuntime.size){File.Delete(part);existing=0;}
                    var req=(HttpWebRequest)WebRequest.Create(url);
                    req.UserAgent="SD-Studio-Setup/"+package.build_version;
                    req.AllowAutoRedirect=true;
                    req.Timeout=30000;req.ReadWriteTimeout=60000;
                    if(existing>0)req.AddRange(existing);
                    using(var resp=(HttpWebResponse)req.GetResponse()){
                        bool append=existing>0&&resp.StatusCode==HttpStatusCode.PartialContent;
                        long written=append?existing:0;
                        long total=comfyuiRuntime.size>0?comfyuiRuntime.size:(resp.ContentLength>0?written+resp.ContentLength:0);
                        var started=DateTime.UtcNow;long sessionBytes=0;long lastTick=Environment.TickCount;
                        using(var rs=resp.GetResponseStream())using(var fs=new FileStream(part,append?FileMode.Append:FileMode.Create,FileAccess.Write)){
                            var buf=new byte[256*1024];int n;
                            while((n=rs.Read(buf,0,buf.Length))>0){
                                if(cancel)throw new OperationCanceledException(T("stopWait"));
                                fs.Write(buf,0,n);written+=n;sessionBytes+=n;
                                if(Environment.TickCount-lastTick>=250){
                                    double sec=Math.Max(0.1,(DateTime.UtcNow-started).TotalSeconds);
                                    double mbps=(sessionBytes/1048576.0)/sec;
                                    double pct=total>0?written*100.0/total:-1;
                                    Report("phase_comfyui_dl",string.Format("{0} ({1:0.0} / {2:0.0} MiB · {3:0.1} MB/s)",comfyuiRuntime.name,written/1048576.0,total/1048576.0,mbps),pct);
                                    lastTick=Environment.TickCount;
                                }
                            }
                        }
                    }
                    Report("phase_comfyui_verify",comfyuiRuntime.name,-1);
                    var actualSize=new FileInfo(part).Length;
                    if(comfyuiRuntime.size>0&&actualSize!=comfyuiRuntime.size)throw new IOException("Size mismatch: "+actualSize+" != "+comfyuiRuntime.size);
                    var actualHash=ComputeFileSha256(part);
                    if(actualHash!=comfyuiRuntime.sha256.ToLowerInvariant())throw new InvalidDataException("SHA-256 mismatch: "+actualHash);
                    if(File.Exists(archive))File.Delete(archive);
                    File.Move(part,archive);
                    ready=true;break;
                }catch(OperationCanceledException){throw;}
                catch(Exception ex){lastErr=ex;Log("COMFYUI_DL_ERROR "+ex.Message);}
            }
            if(!ready)throw new IOException(T("comfyuiDownloadFailed")+(lastErr!=null?" ("+lastErr.Message+")":""));
        }
        Report("phase_comfyui_extract",comfyuiRuntime.name,-1);
        var toolsDir=Path.Combine(workspace,"tools");
        var sevenZip=Path.Combine(toolsDir,"7zr.exe");
        ExtractEmbeddedBinary("7zr.exe",sevenZip);
        var extractOut=Path.Combine(target,comfyuiRuntime.extract_subdir.Replace('/',Path.DirectorySeparatorChar));
        Directory.CreateDirectory(extractOut);
        int exCode=Run(sevenZip,"x -y \"-o"+extractOut.TrimEnd('\\')+"\" "+Quote(archive),null,false);
        Log("COMFYUI_EXTRACT_EXIT="+exCode);
        if(exCode!=0)throw new IOException("ComfyUI extract failed with exit code "+exCode);
        if(NeedsComfyUIDownload())throw new IOException("ComfyUI extraction incomplete");
        try{File.Delete(archive);}catch{}
        if(comfyuiRuntime.extra_pip_packages!=null&&comfyuiRuntime.extra_pip_packages.Length>0){
            Report("phase_comfyui_deps",String.Join(", ",comfyuiRuntime.extra_pip_packages),-1);
            var py=Path.Combine(target,comfyuiRuntime.python_relative.Replace('/',Path.DirectorySeparatorChar));
            var pipArgs="-X utf8 -m pip install --no-warn-script-location --disable-pip-version-check "+String.Join(" ",comfyuiRuntime.extra_pip_packages);
            int pipCode=Run(py,pipArgs,null,false);
            Log("COMFYUI_PIP_EXIT="+pipCode);
        }
    }
    void RunPython(string mode,Action<string> line){
        lastHelperError="";
        string extra="";if(mode=="install"){
            var selection=Path.Combine(workspace,"selection.json");var components=new List<string>{"core"};components.AddRange(ids.Where(id=>choices[id]));File.WriteAllText(selection,json.Serialize(new{language=language,components=components}),new UTF8Encoding(false));extra=" --selection "+Quote(selection)+" --cancel-file "+Quote(cancelFile);if(args.ContainsKey("CACHE"))extra+=" --cache "+Quote(args["CACHE"]);if(args.ContainsKey("OFFLINE"))extra+=" --offline";
        }
        int code=Run(Path.Combine(target,@"comfyui\ComfyUI_windows_portable\python_embeded","python.exe"),"-B -I "+Quote(Path.Combine(target,"installer","installer_support.py"))+" "+mode+" --root "+Quote(target)+extra,line);Log("HELPER_EXIT="+code);if(code==2&&mode=="install"&&cancel)throw new OperationCanceledException(T("stopped"));if(code!=0)throw new IOException(String.IsNullOrEmpty(lastHelperError)?(mode+" exit "+code):lastHelperError);
    }
    int Run(string file,string command,Action<string> line,bool useWorkspaceTemp=true){
        var psi=new ProcessStartInfo(file,command){UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden,WorkingDirectory=Path.GetDirectoryName(file),RedirectStandardOutput=true,RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8};
        if(workspace!=null&&useWorkspaceTemp){psi.EnvironmentVariables["TEMP"]=workspace;psi.EnvironmentVariables["TMP"]=workspace;}
        using(var p=new Process{StartInfo=psi}){
            p.Start();var stdout=Task.Run(delegate{string s;while((s=p.StandardOutput.ReadLine())!=null){Log(s);if(line!=null)line(s);}});var stderr=Task.Run(delegate{string s;while((s=p.StandardError.ReadLine())!=null)Log("STDERR "+s);});
            p.WaitForExit();Task.WaitAll(stdout,stderr);return p.ExitCode;
        }
    }
    void Uninstall(){
        CheckTarget();if(workspace==null)workspace=Workspace();if(logPath==null)logPath=Path.Combine(workspace,"setup.log");
        Report("removeProgress",target,-1);
        if(removeBody){
            StopInstalledClient();
            CheckInstallationProcesses();
            RecordPristineRuntime();
            var installer=Path.Combine(target,"installer");var nonce=Guid.NewGuid().ToString("N");File.WriteAllText(Path.Combine(installer,"uninstall-request.json"),json.Serialize(new{product="sd-studio",root=target,nonce=nonce,data_modules=selectedData.ToArray()}),new UTF8Encoding(false));
            var preserved=new List<string>();if(!selectedData.Contains("auxiliary"))foreach(var item in package.components.Where(m=>m.embedded)){var file=Path.Combine(target,item.path.Replace('/',Path.DirectorySeparatorChar));if(File.Exists(file)){var save=Path.Combine(workspace,"retained-assets",item.path.Replace('/',Path.DirectorySeparatorChar));Directory.CreateDirectory(Path.GetDirectoryName(save));File.Copy(file,save,true);preserved.Add(item.path);}}
            var completion=Path.Combine(workspace,"sd-studio-uninstall.done");bool needsCompletion=File.Exists(Path.Combine(installer,"uninstall-engine-version.txt"));
            // Legacy native uninstaller tries to delete an empty install root, and the temporary file protects the user existing directory.
            var guard=OwnsCreatedRoot(target)?null:Path.Combine(target,".sd-studio-preserve-"+nonce);
            if(guard!=null)using(new FileStream(guard,FileMode.CreateNew,FileAccess.Write)){}
            try{
                var code=Run(NativeUninstaller(),"/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /REQUESTID="+nonce+" /COMPLETIONFILE="+Quote(completion)+" /LOG="+Quote(Path.Combine(workspace,"core.log")),null);
                Log("UNINSTALL_EXIT="+code);KeepCoreLog();
                if(code!=0)throw new IOException(T("uninstallerExit")+code+(language=="ja"?"）":""));
                if(needsCompletion){var deadline=DateTime.UtcNow.AddSeconds(30);while(!File.Exists(completion)&&DateTime.UtcNow<deadline)Thread.Sleep(100);if(!File.Exists(completion)||File.ReadAllText(completion).Trim()!="0")throw new IOException(T("uninstallCleanupIncomplete"));}
            }
            finally{if(guard!=null)File.Delete(guard);}
            if(File.Exists(Path.Combine(target,"installed-product.txt")))throw new IOException(T("removalIncomplete"));
            foreach(var relative in preserved){var destination=Path.Combine(target,relative.Replace('/',Path.DirectorySeparatorChar));if(!File.Exists(destination)){Directory.CreateDirectory(Path.GetDirectoryName(destination));File.Copy(Path.Combine(workspace,"retained-assets",relative.Replace('/',Path.DirectorySeparatorChar)),destination);}}
            RemoveOwnedShortcut();
            ClearInstallRegistry(target);
        }
        RunCleanup();Log("UNINSTALL_COMPLETE");
    }
    void RecordPristineRuntime(){
        var python=Path.Combine(target,@"comfyui\ComfyUI_windows_portable\python_embeded","python.exe");
        var helper=Path.Combine(target,"installer","installer_support.py");
        if(!File.Exists(python)||!File.Exists(helper))return;
        var record=Path.Combine(workspace,"pristine-runtime.json");
        var command="-B -I "+Quote(helper)+" record-pristine-runtime --root "+Quote(target)+" --output "+Quote(record);
        int code=Run(python,command,null);
        if(code!=0){File.Delete(record);Log("PRISTINE_RUNTIME_EXIT="+code);}
    }
    void RunCleanup(){
        var script=Path.Combine(workspace,"cleanup.ps1");var moduleFile=Path.Combine(workspace,"data-modules.json");var runtimeFile=Path.Combine(workspace,"runtime-assets.json");
        File.WriteAllText(moduleFile,ResourceText("DataModules"),new UTF8Encoding(false));File.WriteAllText(runtimeFile,ResourceText("RuntimeAssets"),new UTF8Encoding(false));File.WriteAllText(script,ResourceText("UninstallCleanup"),new UTF8Encoding(true));
        var command="-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "+Quote(script)+" -Root "+Quote(target)+" -ModuleCatalog "+Quote(moduleFile)+" -RuntimeCatalog "+Quote(runtimeFile)+(selectedData.Count>0?" -Modules "+Quote(String.Join(",",selectedData)):"")+(!removeBody?" -DataOnly":" -FinalizeRoot -PristineRuntime "+Quote(Path.Combine(workspace,"pristine-runtime.json")));
        var code=Run(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System),"WindowsPowerShell","v1.0","powershell.exe"),command,null);if(code!=0)throw new IOException(T("cleanupExit")+code+(language=="ja"?"）":""));
    }
    void RemoveOwnedShortcut(){
        try {
            var path = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "SD Studio.lnk");
            StudioShortcut.Update(target, path, true);
        } catch(Exception e) { Log("SHORTCUT_NOTE " + e.GetType().Name); }
    }
    void KeepFailureLogs(){
        if(workspace==null||logPath==null||!logPath.StartsWith(workspace+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase))return;
        foreach(var folder in new[]{Path.Combine(target,"installer","logs")}){
            try{Directory.CreateDirectory(folder);var saved=Path.Combine(folder,DateTime.UtcNow.ToString("yyyyMMdd-HHmmss")+"-"+Guid.NewGuid().ToString("N").Substring(0,8)+".log");File.Copy(logPath,saved,true);if(File.Exists(Path.Combine(workspace,"core.log")))File.Copy(Path.Combine(workspace,"core.log"),saved+".core.log",true);logPath=saved;return;}catch(IOException){}catch(UnauthorizedAccessException){}
        }
    }
    void KeepCoreLog(){try{if(workspace!=null&&logPath!=null&&File.Exists(Path.Combine(workspace,"core.log")))File.Copy(Path.Combine(workspace,"core.log"),logPath+".core.log",true);}catch(IOException){}catch(UnauthorizedAccessException){}}
    void Cleanup(){
        if(workspace==null||busy)return;
        // Only the unique folder created by this process, never installation/user data.
        try{if(Path.GetFileName(workspace).StartsWith(".sd-studio-setup-")&&(File.GetAttributes(workspace)&FileAttributes.ReparsePoint)==0){
            if(failure!="")KeepFailureLogs();
            for(int attempt=0;attempt<12;attempt++){
                try{Directory.Delete(workspace,true);return;}
                catch(IOException){Thread.Sleep(150);}
                catch(UnauthorizedAccessException){Thread.Sleep(150);}
            }
            if(Directory.Exists(workspace))deferredCleanupWorkspace=workspace;
        }}catch(IOException){}catch(UnauthorizedAccessException){}
    }
}
}
