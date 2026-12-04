param([ValidateRange(-1,1)][int]$UsbMode=-1,[switch]$AllowStockStatus,[switch]$FlashUpdateDevice,[switch]$ExperimentalUpdate32,[switch]$TestUpdateCodec,[switch]$TestUpdateInput,[switch]$ProbeUpdateDevice,[ValidateRange(-1,50)][int]$Pulses=-1,[ValidateRange(-1,20)][int]$Gain=-1,[switch]$MonitorPhases,[switch]$MonitorGamepad,[switch]$MonitorChatter,[ValidateRange(-1,1)][int]$ReverseDirection=-1,[ValidateRange(-1,1)][int]$DigitalMode=-1,[switch]$MeasureScan,[switch]$SampleRam,[switch]$TestTimingCodec,[switch]$CheckRamRetention,[ValidateRange(-1,15)][int]$TimingField=-1,[ValidateRange(-1,2000)][int]$TimingValue=-1,[ValidateRange(-1,17)][int]$KeyboardField=-1,[ValidateRange(-1,231)][int]$KeyboardValue=-1,[ValidateRange(-1,3)][int]$ControlLed=-1)
$ErrorActionPreference='Stop'
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
using System.Diagnostics;
using System.IO;
using System.Threading;
using Microsoft.Win32.SafeHandles;
public static class Ss001Deadzone {
 [StructLayout(LayoutKind.Sequential)] public struct Attr {public int Size;public ushort VendorID,ProductID,VersionNumber;}
 [StructLayout(LayoutKind.Sequential)] public struct Caps {
  public ushort Usage,UsagePage,InputReportByteLength,OutputReportByteLength,FeatureReportByteLength;
  [MarshalAs(UnmanagedType.ByValArray,SizeConst=17)] public ushort[] Reserved;
  public ushort NumberLinkCollectionNodes,NumberInputButtonCaps,NumberInputValueCaps,NumberInputDataIndices,NumberOutputButtonCaps,NumberOutputValueCaps,NumberOutputDataIndices,NumberFeatureButtonCaps,NumberFeatureValueCaps,NumberFeatureDataIndices;
 }
 [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)] public static extern SafeFileHandle CreateFile(string p,uint a,uint s,IntPtr sa,uint c,uint f,IntPtr t);
 [DllImport("hid.dll")] public static extern bool HidD_GetAttributes(SafeFileHandle h,ref Attr a);
 [DllImport("hid.dll")] public static extern bool HidD_GetPreparsedData(SafeFileHandle h,out IntPtr p);
 [DllImport("hid.dll")] public static extern bool HidD_FreePreparsedData(IntPtr p);
 [DllImport("hid.dll")] public static extern int HidP_GetCaps(IntPtr p,out Caps c);
 [DllImport("hid.dll",SetLastError=true)] public static extern bool HidD_SetFeature(SafeFileHandle h,byte[] b,int n);
 [DllImport("hid.dll",SetLastError=true)] public static extern bool HidD_GetFeature(SafeFileHandle h,byte[] b,int n);
 public static bool IsGamepad(SafeFileHandle handle) {
  IntPtr data;
  if(!HidD_GetPreparsedData(handle,out data))return false;
  try {
   Caps caps;
   return HidP_GetCaps(data,out caps)==0x00110000 && caps.UsagePage==1 &&
     caps.Usage==4 && caps.InputReportByteLength==6;
  } finally { HidD_FreePreparsedData(data); }
 }
 public static void MonitorGamepad(SafeFileHandle handle) {
  // HID-Light uses ID 1. Windows prefixes unnumbered reports with zero.
  using(var stream=new FileStream(handle,FileAccess.Read,1,false)) {
   var report=new byte[6];
   int previous=-1;
   while(stream.Read(report,0,report.Length)==report.Length) {
    if(report[0]!=0 && report[0]!=1)continue;
    int axis=report[1], buttons=report[3]|(report[4]<<8);
    int sample=axis|(buttons<<8);
    if(sample==previous)continue;
    previous=sample;
    Console.WriteLine(axis+","+buttons);
   }
  }
 }
 public static bool HasGamepadLed(SafeFileHandle handle) {
  IntPtr data;
  if(!HidD_GetPreparsedData(handle,out data))return false;
  try {
   Caps caps;
   return HidP_GetCaps(data,out caps)==0x00110000 && caps.UsagePage==1 &&
     caps.Usage==4 && caps.InputReportByteLength==6 && caps.OutputReportByteLength==3;
  } finally { HidD_FreePreparsedData(data); }
 }
 public static void ControlGamepadLed(string path,int flags) {
  const uint overlapped=0x40000000;
  using(var input=CreateFile(path,0x80000000,3,IntPtr.Zero,3,overlapped,IntPtr.Zero))
  using(var output=CreateFile(path,0x40000000,3,IntPtr.Zero,3,overlapped,IntPtr.Zero)) {
   if(input.IsInvalid || output.IsInvalid)throw new IOException("SS001 LED interface is unavailable.");
   using(var reader=new FileStream(input,FileAccess.Read,1,true))
   using(var writer=new FileStream(output,FileAccess.Write,1,true)) {
    var command=System.Threading.Tasks.Task.Run(()=>Console.ReadLine());
    var report=new byte[6];
    var pending=reader.BeginRead(report,0,report.Length,null,null);
    int buttons=0;
    bool ready=false;
    try {
     while(true) {
      if(command.IsCompleted) {
       string line=command.GetAwaiter().GetResult();
       if(line==null)break;
       int value;
       if(Int32.TryParse(line,out value) && value>=0 && value<=3)flags=value;
       command=System.Threading.Tasks.Task.Run(()=>Console.ReadLine());
      }
      if(pending.IsCompleted) {
       if(reader.EndRead(pending)!=report.Length)break;
       if(report[0]==1)buttons=report[3]&127;
       pending=reader.BeginRead(report,0,report.Length,null,null);
      }
      int mask=(flags&2)!=0 ? 0 : buttons^((flags&1)!=0 ? 127 : 0);
      SendUpdateReport(writer,output,new byte[]{1,(byte)mask,0});
      if(!ready){Console.WriteLine("ready");ready=true;}
      Thread.Sleep(4);
     }
    } finally {
     CancelIoEx(input,IntPtr.Zero);
     try {SendUpdateReport(writer,output,new byte[]{1,0,0});} catch(IOException) {}
    }
   }
  }
 }
 public static int[] UpdateCaps(SafeFileHandle h){
  var a=new Attr();a.Size=Marshal.SizeOf(typeof(Attr));
  if(!HidD_GetAttributes(h,ref a) || a.VendorID!=0x034c || a.ProductID!=0x0368 || a.VersionNumber!=0x0100)return null;
  IntPtr p;if(!HidD_GetPreparsedData(h,out p))return null;
  try {
   Caps c;
   if(HidP_GetCaps(p,out c)<0)return null;
   return new int[]{c.UsagePage,c.Usage,c.InputReportByteLength,c.OutputReportByteLength,c.FeatureReportByteLength};
  } finally {HidD_FreePreparsedData(p);}
 }
 const int UpdateReportLength = 49;
 const int UpdateReportIntervalMs = 47;
 const int UpdatePostSendMinMs = 10;

 static int UpdateReportWaitMs(long sendElapsedMs,bool lastReport,bool experimental=false){
  if(lastReport || experimental)return UpdateReportIntervalMs;
  return (int)Math.Max(UpdatePostSendMinMs,UpdateReportIntervalMs-sendElapsedMs);
 }
 // A one-byte stream buffer makes every full HID report bypass buffering.
 const int UpdateStreamBufferSize = 1;
 static readonly byte[] SyncRequestMasks = { 0x43, 0x29, 0x23, 0x83, 0x07 };
 static readonly byte[] SyncReplyMasks = { 0x34, 0x92, 0x32, 0x38, 0x70, 0x51 };

 [DllImport("kernel32.dll", SetLastError=true)]
 static extern bool CancelIoEx(SafeFileHandle handle, IntPtr overlapped);

 static byte[] UpdateReport(){
  var report=new byte[UpdateReportLength];
  report[0]=1;
  return report;
 }
 static byte[] DateFields(DateTime now){
  return new byte[]{ unchecked((byte)now.Year), (byte)now.Month, (byte)now.Day,
                     (byte)now.Hour, (byte)now.Minute, (byte)now.Second };
 }
 static byte[] SyncRequest(byte[] fields){
  var report=UpdateReport();
  report[1]=0x88;report[2]=0x99;
  report[8]=(byte)(fields[5]^0x15);
  for(int i=0;i<5;i++)report[i+3]=(byte)(fields[i]^SyncRequestMasks[i]^report[8]);
  return report;
 }
 static bool SyncMatches(byte[] report,byte[] fields){
  if(report[0]!=1 || report[1]!=0x88 || report[2]!=0x99)return false;
  for(int i=0;i<fields.Length;i++)
   if((report[i+3]^SyncReplyMasks[i])!=fields[i])return false;
  return true;
 }
 static byte[] PayloadReport(byte[] image,int offset,int payloadBytes){
  var report=UpdateReport();
  Buffer.BlockCopy(image,offset,report,1,payloadBytes);
  return report;
 }
 static void AwaitIO(SafeFileHandle handle,IAsyncResult operation,int milliseconds){
  if(operation.AsyncWaitHandle.WaitOne(milliseconds))return;
  CancelIoEx(handle,IntPtr.Zero);
  throw new IOException("SS001 USB response timed out.");
 }
 static void SendUpdateReport(FileStream writer,SafeFileHandle output,byte[] report){
  var operation=writer.BeginWrite(report,0,report.Length,null,null);
  AwaitIO(output,operation,3000);
  writer.EndWrite(operation);
 }
 public static int FlashUpdate(string path,byte[] image,bool experimental){
  if(image.Length!=0x4000)throw new ArgumentException("The SS001 update image must be 16384 bytes.");
  const uint read=0x80000000, write=0x40000000, overlapped=0x40000000;
  using(var input=CreateFile(path,read,3,IntPtr.Zero,3,overlapped,IntPtr.Zero))
  using(var output=CreateFile(path,write,3,IntPtr.Zero,3,overlapped,IntPtr.Zero)){
   if(input.IsInvalid || output.IsInvalid)throw new IOException("Cannot open the SS001 update interface.");
   var caps=UpdateCaps(input);
   if(caps==null || caps[0]!=1 || caps[1]!=4 || caps[2]!=49 || caps[3]!=49 || caps[4]!=49)
    throw new IOException("The SS001 update interface changed.");
   using(var reader=new FileStream(input,FileAccess.Read,UpdateStreamBufferSize,true))
   using(var writer=new FileStream(output,FileAccess.Write,UpdateStreamBufferSize,true)){
    var fields=DateFields(DateTime.Now);
    var reply=UpdateReport();
    var operation=reader.BeginRead(reply,0,reply.Length,null,null);
    bool synced=false;
    try {
     SendUpdateReport(writer,output,SyncRequest(fields));
     var timer=Stopwatch.StartNew();
     while(timer.ElapsedMilliseconds<2000){
      AwaitIO(input,operation,Math.Max(1,2000-(int)timer.ElapsedMilliseconds));
      if(reader.EndRead(operation)!=reply.Length)throw new IOException("Incomplete HID input report.");
      if(SyncMatches(reply,fields)){synced=true;break;}
      operation=reader.BeginRead(reply,0,reply.Length,null,null);
     }
    } finally { if(!synced)CancelIoEx(input,IntPtr.Zero); }
    if(!synced)throw new IOException("No matching SS001 synchronization response.");
    Thread.Sleep(110);
    SendUpdateReport(writer,output,PayloadReport(System.Text.Encoding.ASCII.GetBytes("ChengJun"),0,8));
    Thread.Sleep(10);
    var reportTimer=new Stopwatch();
    int payloadBytes=experimental ? 32 : 8;
    for(int offset=0;offset<image.Length;offset+=payloadBytes){
     reportTimer.Restart();
     try {SendUpdateReport(writer,output,PayloadReport(image,offset,payloadBytes));}
     catch(IOException error){throw new IOException("Transfer interrupted at byte "+offset+". Re-enter update mode before retrying.",error);}
     // The captured interval includes USB I/O. Keep a post-send floor
     // and preserve the full settling time after the final report.
     int sent=offset+payloadBytes;
     int wait=UpdateReportWaitMs(reportTimer.ElapsedMilliseconds,sent==image.Length,experimental);
     if(wait>0)Thread.Sleep(wait);
     if(sent%512==0)Console.WriteLine("progress="+sent);
    }
    return image.Length;
   }
  }
 }
 public static void TestUpdateCodec(){
  if(UpdateReportWaitMs(0,false)!=47 || UpdateReportWaitMs(8,false)!=39 ||
     UpdateReportWaitMs(42,false)!=10 || UpdateReportWaitMs(80,false)!=10 ||
     UpdateReportWaitMs(8,true)!=47 || UpdateReportWaitMs(0,false,true)!=47 ||
     UpdateReportWaitMs(80,false,true)!=47 || UpdateReportWaitMs(0,true,true)!=47)
   throw new InvalidOperationException("Update report pacing regression.");
  var fields=DateFields(new DateTime(2026,12,1,19,40,54));
  var request=SyncRequest(fields);
  if(BitConverter.ToString(request,0,9)!="01-88-99-8A-06-01-B3-0C-23")
   throw new InvalidOperationException("Sync request differs from the live capture.");
  TestUpdateReportDelivery(request);
  var reply=UpdateReport();
  byte[] observed={0x01,0x88,0x99,0xde,0x9e,0x33,0x2b,0x58,0x67};
  Buffer.BlockCopy(observed,0,reply,0,observed.Length);
  if(!SyncMatches(reply,fields))throw new InvalidOperationException("Sync response fixture failed.");
  reply[8]^=1;
  if(SyncMatches(reply,fields))throw new InvalidOperationException("Corrupt sync response accepted.");
  var image=new byte[0x4000];
  for(int i=0;i<image.Length;i++)image[i]=(byte)(i^(i>>8));
  foreach(int payloadBytes in new[]{8,32}){
   int reports=0;
   for(int offset=0;offset<image.Length;offset+=payloadBytes){
    var report=PayloadReport(image,offset,payloadBytes);
    if(report.Length!=49 || report[0]!=1)throw new InvalidOperationException("Bad report envelope.");
    for(int i=0;i<payloadBytes;i++)if(report[i+1]!=image[offset+i])throw new InvalidOperationException("Bad report payload.");
    for(int i=1+payloadBytes;i<49;i++)if(report[i]!=0)throw new InvalidOperationException("Bad reserved bytes.");
    reports++;
   }
   if(reports!=(payloadBytes==32?512:2048))throw new InvalidOperationException("Bad report count.");
  }
 }

 static void TestUpdateReportDelivery(byte[] request){
  string path=Path.GetTempFileName();
  try {
   using(var writer=new FileStream(path,FileMode.Open,FileAccess.Write,FileShare.ReadWrite,UpdateStreamBufferSize,true)){
    var output=writer.SafeFileHandle;
    SendUpdateReport(writer,output,request);
    // Check before Flush/Dispose so the test catches a buffered EndWrite.
    if(new FileInfo(path).Length!=request.Length)
     throw new InvalidOperationException("First report was buffered instead of being delivered.");
    SendUpdateReport(writer,output,request);
    if(new FileInfo(path).Length!=2*request.Length)
     throw new InvalidOperationException("The next report was buffered.");
   }
  } finally {File.Delete(path);}
 }
 public static bool IsStock(SafeFileHandle h){
  var a=new Attr();a.Size=Marshal.SizeOf(typeof(Attr));
  return HidD_GetAttributes(h,ref a) && a.VendorID==0x1ccf && a.ProductID==0x8048 && a.VersionNumber==0x0100;
 }
 public static bool Qualified(SafeFileHandle h){
  var a=new Attr();a.Size=Marshal.SizeOf(typeof(Attr));
  if(!HidD_GetAttributes(h,ref a))return false;
  if(a.VersionNumber==0x9669 || a.VersionNumber==0x966a || a.VersionNumber==0x966b || (a.VersionNumber==0x966c || a.VersionNumber==0x966d || a.VersionNumber==0x966e || a.VersionNumber==0x966f || a.VersionNumber==0x9670 || a.VersionNumber==0x9671 || a.VersionNumber==0x9672 || a.VersionNumber==0x9673 || a.VersionNumber==0x9674 || a.VersionNumber==0x9675)){
   if(!((a.VendorID==0x034c && a.ProductID==0x0368 && a.VersionNumber==0x9675) || (a.VendorID==0xfeed && a.ProductID==0) || (a.VendorID==0x1ccf && a.ProductID==0x1018)))return false;
  }else if(a.VendorID!=0x1ccf || a.ProductID!=0x8048 ||
     (a.VersionNumber<0x9651 || (a.VersionNumber>0x9665 && a.VersionNumber!=0x9667 && a.VersionNumber!=0x9668)))return false;
  IntPtr p;if(!HidD_GetPreparsedData(h,out p))return false;
  try {Caps c;return HidP_GetCaps(p,out c)>=0 && c.UsagePage==1 && c.Usage==2 && c.InputReportByteLength==5 && c.OutputReportByteLength==0 && c.FeatureReportByteLength==65;}
  finally {HidD_FreePreparsedData(p);}
 }
 public static int Revision(SafeFileHandle h) {
  var a=new Attr();a.Size=Marshal.SizeOf(typeof(Attr));
  if(!HidD_GetAttributes(h,ref a))throw new InvalidOperationException("Cannot read device revision");
  return a.VersionNumber;
 }
 public static bool Persistent(SafeFileHandle h) {
  var a=new Attr();a.Size=Marshal.SizeOf(typeof(Attr));
  if(!HidD_GetAttributes(h,ref a))throw new InvalidOperationException("Cannot read device revision");
  return a.VersionNumber>=0x9652;
 }
 public static int[] Read(SafeFileHandle h) {
  var b=new byte[65];
  if(!HidD_GetFeature(h,b,b.Length) || b[0]!=0 || b[1]!=0x44 || b[2]!=0x5a ||
     b[3]!=0x50 || b[4]!=0x31 || b[5]>50)return null;
  var a=new Attr();a.Size=Marshal.SizeOf(typeof(Attr));
  if(!HidD_GetAttributes(h,ref a))return null;
  int gain=a.VersionNumber>=0x9653 ? b[6] : -1;
  int phases=a.VersionNumber>=0x9654 ? b[7] : -1;
  int reverse=a.VersionNumber>=0x9657 ? b[8] : -1;
  int digital=a.VersionNumber>=0x9658 ? b[9] : -1;
  if(gain>20 || phases>3 || reverse>1 || digital>1)return null;
  if(a.VersionNumber==0x9667 || a.VersionNumber==0x9668 || a.VersionNumber==0x9669 || a.VersionNumber==0x966a || a.VersionNumber==0x966b || (a.VersionNumber==0x966c || a.VersionNumber==0x966d || a.VersionNumber==0x966e || a.VersionNumber==0x966f || a.VersionNumber==0x9670 || a.VersionNumber==0x9671 || a.VersionNumber==0x9672 || a.VersionNumber==0x9673 || a.VersionNumber==0x9674 || a.VersionNumber==0x9675)){
    bool hasMode=a.VersionNumber==0x9669 || a.VersionNumber==0x966a || a.VersionNumber==0x966b || (a.VersionNumber==0x966c || a.VersionNumber==0x966d || a.VersionNumber==0x966e || a.VersionNumber==0x966f || a.VersionNumber==0x9670 || a.VersionNumber==0x9671 || a.VersionNumber==0x9672 || a.VersionNumber==0x9673 || a.VersionNumber==0x9674 || a.VersionNumber==0x9675);
   int[] keyboard=null;
   bool unified=(b[20]&0xfc)==0x40 && DelayValue(b[22])>=0 && a.VersionNumber==0x9675;
   int savedMode=(b[20]>>1)&1;
   if(unified)b[20]&=1;
   int delay=DelayValue(b[22]);
   if(hasMode && (b[22]==0xc9 || delay>=0)){
    keyboard=UnpackKeyboard(b);
    if(keyboard==null)return null;
   }
   var timing=ParseTimingFields(b,hasMode);
    if(hasMode && (b[20]!=1 || b[21]!=1 || !((a.VendorID==0x1ccf && a.ProductID==0x1018) || (a.VendorID==0x034c && a.ProductID==0x0368 && a.VersionNumber==0x9675))))return null;
   if(timing==null || timing[0]/100!=gain)return null;
    var values=new int[6+timing.Length+(keyboard==null?0:17)+(delay>=0?1:0)+(unified?1:0)];
   values[0]=b[5];values[1]=gain;values[2]=phases;values[3]=reverse;values[4]=digital;values[5]=-1;
   Array.Copy(timing,0,values,6,timing.Length);
   if((a.VersionNumber==0x9673 || a.VersionNumber==0x9674 || a.VersionNumber==0x9675) && keyboard!=null){
    values[7]+=250*(keyboard[14]&1);
    keyboard[14]&=~1;
   }
   if(keyboard!=null)Array.Copy(keyboard,0,values,6+timing.Length,17);
   if(delay>=0)values[39]=delay;
   if(unified)values[40]=savedMode;
   return values;
  }
  int scanCount=a.VersionNumber>=0x9663 ? b[10] : -1;
  int paddingStart=a.VersionNumber>=0x9664 ? 60 : scanCount>=0 ? 11 : digital>=0 ? 10 : reverse>=0 ? 9 : phases>=0 ? 8 : gain>=0 ? 7 : 6;
  for(int i=paddingStart;i<b.Length;i++)if(b[i]!=0)return null;
  return new int[]{b[5],gain,phases,reverse,digital,scanCount};
 }
 public static byte[] ReadChatter(SafeFileHandle h) {
  var b=new byte[65];
  return HidD_GetFeature(h,b,b.Length) ? DecodeChatter(b) : null;
 }
 // Extract the C9 extension, then reuse the C8 timing and monitor parsers.
 static int DelayValue(byte marker){if(marker>=0x80 && marker<=0xb2)return marker-0x80;
  return marker>=51 && marker<=100 ? marker : -1;}
 static int[] UnpackKeyboard(byte[] b){
  if(b.Length!=65 || (b[22]!=0xc9 && DelayValue(b[22])<0) || b[20]>1)return null;
  var keys=new int[17];keys[0]=b[20];keys[1]=b[21];
  for(int i=2;i<=16;i++)keys[i]=b[48+i];
  for(int i=1;i<=16;i++)if(keys[i]>231)return null;
  b[20]=b[21]=1;b[22]=0xc8;Array.Clear(b,50,15);
  return keys;
 }
 static byte[] DecodeChatter(byte[] b) {
  if(b.Length==65 && DelayValue(b[22])>=0 && (b[20]&0xfc)==0x40)b[20]&=1;
  if(b.Length==65 && (b[22]==0xc9 || DelayValue(b[22])>=0) && UnpackKeyboard(b)==null)return null;
  if(b.Length!=65 || b[0]!=0 || b[1]!=0x44 || b[2]!=0x5a || b[3]!=0x50 || b[4]!=0x31 ||
     (b[22]!=0xc7 && b[22]!=0xc8))return null;
  bool compact=b[22]==0xc8;
  if(compact)for(int i=43;i<50;i++)if(b[i]>16)return null;
  for(int i=compact?50:42;i<b.Length;i++)if(b[i]!=0)return null;
  var result=new byte[19];
  Array.Copy(b,23,result,0,3);
  Array.Copy(b,compact?27:26,result,3,16);
  return result;
 }
 public static byte[] ReadRam(SafeFileHandle h) {
  var a=new Attr();a.Size=Marshal.SizeOf(typeof(Attr));
  if(!HidD_GetAttributes(h,ref a) || a.VersionNumber!=0x9664 && a.VersionNumber!=0x9665)return null;
  var b=new byte[65];
  if(!HidD_GetFeature(h,b,b.Length) || b[0]!=0 || b[1]!=0x44 || b[2]!=0x5a ||
     b[3]!=0x50 || b[4]!=0x31 || b[5]>50 || b[6]>20 || b[7]>3 || b[8]>1 || b[9]>1)return null;
  for(int i=60;i<b.Length;i++)if(b[i]!=0)return null;
  var sample=new byte[49];Array.Copy(b,11,sample,0,sample.Length);
  return sample;
 }
 public static int RamPage(SafeFileHandle h) {
  var a=new Attr();a.Size=Marshal.SizeOf(typeof(Attr));
  if(!HidD_GetAttributes(h,ref a))return -1;
  return a.VersionNumber==0x9665 ? 0x81 : a.VersionNumber==0x9664 ? 0x80 : -1;
 }
 public static int SendRamPattern(SafeFileHandle h, int seed) {
  if(RamPage(h)!=0x81 || seed<0 || seed>255)return 87;
  var b=CreateSettingsFrame(0);
  b[7]=0x50;b[8]=0xa5;b[17]=(byte)seed;b[18]=0;
  FinishSettingsFrame(b);
  return HidD_SetFeature(h,b,b.Length) ? 0 : Marshal.GetLastWin32Error();
 }
 public static int Send(SafeFileHandle h,int pulses,int gain,int reverse,int digital) {
  if(pulses<0 || pulses>50 || gain < -1 || gain>20 || reverse < -1 || reverse > 1 || digital < -1 || digital > 1 || (gain>=0 && reverse>=0) ||
     (digital>=0 && (gain>=0 || reverse>=0)))return 87;
  var b=CreateSettingsFrame(pulses);
  if(gain>=0){b[7]=0x47;b[17]=(byte)gain;b[18]=0;}
  if(reverse>=0){b[7]=0x52;b[17]=(byte)reverse;b[18]=0;}
  if(digital>=0){b[7]=0x44;b[17]=(byte)digital;b[18]=0;}
  FinishSettingsFrame(b);
  if(HidD_SetFeature(h,b,b.Length))return 0;
  return Marshal.GetLastWin32Error();
 }
 private static byte[] CreateSettingsFrame(int pulses) {
  var b=new byte[65];
  b[1]=0x53;b[2]=0x36;b[3]=0x43;b[4]=0x31;b[5]=1;b[6]=1;
  b[11]=0x74;b[12]=1;b[14]=(byte)pulses;b[17]=0xd0;b[18]=7;
  return b;
 }
 private static void FinishSettingsFrame(byte[] b) {
  int crc=0xffff;
  for(int i=1;i<=62;i++){
   crc^=b[i]<<8;
   for(int bit=0;bit<8;bit++) crc=((crc<<1)^((crc&0x8000)!=0?0x1021:0))&0xffff;
  }
  b[63]=(byte)crc;b[64]=(byte)(crc>>8);
 }
 public static int SendMode(SafeFileHandle h,int mode,int pulses){
  if(mode<0 || mode>1)return 87;
  var b=CreateSettingsFrame(pulses);
  b[7]=0x4d;b[17]=(byte)mode;b[18]=0;
  FinishSettingsFrame(b);
  return HidD_SetFeature(h,b,b.Length)?0:Marshal.GetLastWin32Error();
 }
 public static int SendKeyboard(SafeFileHandle h,int field,int value,int pulses){
  if(field<0 || field>17 || value<0 || value>(field==0?1:field==17?100:231))return 87;
  var b=CreateSettingsFrame(pulses);
  b[7]=0x4b;b[8]=(byte)field;b[17]=(byte)value;b[18]=0;
  FinishSettingsFrame(b);
  return HidD_SetFeature(h,b,b.Length)?0:Marshal.GetLastWin32Error();
 }
 public static int SendTiming(SafeFileHandle h,int field,int value,int pulses) {
  var a=new Attr();a.Size=Marshal.SizeOf(typeof(Attr));
  if(!HidD_GetAttributes(h,ref a) || (a.VersionNumber!=0x9667 && a.VersionNumber!=0x9668 && a.VersionNumber!=0x9669 && a.VersionNumber!=0x966a && a.VersionNumber!=0x966b && a.VersionNumber!=0x966c && a.VersionNumber!=0x966d && a.VersionNumber!=0x966e && a.VersionNumber!=0x966f && a.VersionNumber!=0x9670 && a.VersionNumber!=0x9671 && a.VersionNumber!=0x9672 && a.VersionNumber!=0x9673 && a.VersionNumber!=0x9674 && a.VersionNumber!=0x9675))return 87;
  if(field==1 && value>255 && a.VersionNumber!=0x9673 && a.VersionNumber!=0x9674 && a.VersionNumber!=0x9675)return 87;
  var b=BuildTimingFrame(field,value,pulses);
  return HidD_SetFeature(h,b,b.Length) ? 0 : Marshal.GetLastWin32Error();
 }
 public static byte[] BuildTimingFrame(int field,int value,int pulses) {
  if(field<0 || field>15 || value<0 || value>(field==0?2000:field==1?500:255) || pulses<0 || pulses>50)
   throw new ArgumentOutOfRangeException("field or value");
  var frame=CreateSettingsFrame(pulses);
  frame[7]=0x54;frame[8]=(byte)field;frame[17]=(byte)value;frame[18]=(byte)(value>>8);
  if(field==1 && value>255){frame[17]=(byte)(value-250);frame[18]=1;}
  FinishSettingsFrame(frame);
  return frame;
 }
 public static int[] ParseTimingFields(byte[] b,bool hasMode=false) {
  if(b==null || b.Length!=65 || b[0]!=0 || b[1]!=0x44 || b[2]!=0x5a ||
     b[3]!=0x50 || b[4]!=0x31 || b[5]>50 || b[6]>20 || b[7]>3 || b[8]>1 || b[9]>1)return null;
  if(hasMode && (b[20]>1 || b[21]>1))return null;
  int paddingStart=hasMode && b[22]==0xc8 ? 50 : hasMode && b[22]==0xc7 ? 42 : hasMode ? 22 : 20;
  if(paddingStart==50)for(int i=43;i<50;i++)if(b[i]>16)return null;
  for(int i=paddingStart;i<b.Length;i++)if(b[i]!=0)return null;
  int gain=b[10]|(b[11]<<8);
  if(gain>2000)return null;
  var timings=new int[paddingStart==50?16:9];
  timings[0]=gain;
  for(int i=1;i<9;i++)timings[i]=b[11+i];
  if(paddingStart==50)for(int i=0;i<7;i++)timings[9+i]=b[43+i];
  return timings;
 }
 public static void TestTimingCodec() {
  var gain=BuildTimingFrame(0,2000,0);
  var hold=BuildTimingFrame(1,255,0);
  var last=BuildTimingFrame(8,5,0);
  if(gain[7]!=0x54 || gain[17]!=0xd0 || gain[18]!=7 || gain[63]!=0xf3 || gain[64]!=0x7e ||
     hold[63]!=0x38 || hold[64]!=0x77 || last[63]!=0xcd || last[64]!=0x93)
   throw new InvalidOperationException("SET frame differs from the firmware fixtures");
  var reply=new byte[65];reply[1]=0x44;reply[2]=0x5a;reply[3]=0x50;reply[4]=0x31;
  reply[12]=15;
  for(int i=0;i<7;i++)reply[13+i]=(byte)(10+i);
  for(int value=0;value<=2000;value++){
   var frame=BuildTimingFrame(0,value,50);
   if(frame[14]!=50 || (frame[17]|(frame[18]<<8))!=value)throw new InvalidOperationException("gain encode");
   reply[10]=(byte)value;reply[11]=(byte)(value>>8);
   var read=ParseTimingFields(reply);
   if(read==null || read[0]!=value || read[1]!=15 || read[8]!=16)throw new InvalidOperationException("gain decode");
  }
   reply[20]=1;reply[21]=1;
   if(ParseTimingFields(reply,true)==null)throw new InvalidOperationException("fixed Entry mode fields rejected");
   reply[21]=2;
   if(ParseTimingFields(reply,true)!=null)throw new InvalidOperationException("invalid active mode accepted");
   reply[21]=1;reply[22]=1;
   if(ParseTimingFields(reply,true)!=null)throw new InvalidOperationException("mode padding accepted");
   reply[22]=0xc8;reply[25]=255;reply[26]=127;
   for(int i=0;i<16;i++)reply[27+i]=(byte)(i+1);
   reply[49]=16;
   var sample=DecodeChatter(reply);
   if(ParseTimingFields(reply,true)==null || sample==null || sample[2]!=255 ||
      sample[3]!=1 || sample[18]!=16)throw new InvalidOperationException("compact monitor decode");
   reply[22]=0xc9;reply[20]=1;reply[21]=0xe0;
   for(int i=50;i<65;i++)reply[i]=(byte)(i+10);
   reply[64]=0xe7;
   var extended=(byte[])reply.Clone();
   var keyboard=UnpackKeyboard(reply);
   if(keyboard==null || keyboard[0]!=1 || keyboard[1]!=0xe0 || keyboard[2]!=60 || keyboard[16]!=0xe7 ||
      ParseTimingFields(reply,true)==null || DecodeChatter(extended)==null)throw new InvalidOperationException("keyboard readback");
   reply[49]=17;
   if(ParseTimingFields(reply,true)!=null || DecodeChatter(reply)!=null)throw new InvalidOperationException("invalid release timing accepted");
  try { BuildTimingFrame(7,256,0);throw new InvalidOperationException("out-of-range timing accepted"); }
  catch(ArgumentOutOfRangeException) {}
 }

}
"@
function Read-UpdateImage {
 $image=[Convert]::FromBase64String([Console]::In.ReadToEnd().Trim())
 if($image.Length -ne 0x4000){throw 'The SS001 update image must be 16384 bytes.'}
 return ,$image
}
if($TestUpdateInput){
 $image=Read-UpdateImage
 $sha=[Security.Cryptography.SHA256]::Create()
 try { [BitConverter]::ToString($sha.ComputeHash($image)).Replace('-','').ToLowerInvariant() }
 finally { $sha.Dispose() }
 return
}
if($TestUpdateCodec){
 [Ss001Deadzone]::TestUpdateCodec()
 'PASS: unbuffered report delivery, captured sync request/reply and all 2048 standard / 512 experimental report offsets'
 return
}
if($ProbeUpdateDevice -or $FlashUpdateDevice){
 $pattern='(\\\\\?\\HID#VID_034C&PID_0368&MI_01#[^\r\n]+)'
 $paths=@(& (Join-Path $env:SystemRoot 'System32\pnputil.exe') /enum-interfaces /enabled |
  Select-String $pattern | ForEach-Object {$_.Matches[0].Groups[1].Value.Trim()} |
  Where-Object {$_ -match '#\{4d1e55b2-f16f-11cf-88cb-001111000030\}$'} | Sort-Object -Unique)
 $matchesFound=@(foreach($devicePath in $paths){
  $device=[Ss001Deadzone]::CreateFile($devicePath,0,3,[IntPtr]::Zero,3,0,[IntPtr]::Zero)
  try {
   if(!$device.IsInvalid){
    $caps=[Ss001Deadzone]::UpdateCaps($device)
    if($null -ne $caps -and $caps[0] -eq 1 -and $caps[1] -eq 4 -and $caps[2] -eq 49 -and $caps[3] -eq 49 -and $caps[4] -eq 49){
     [pscustomobject]@{Path=$devicePath;Caps=$caps}
    }
   }
  } finally {$device.Dispose()}
 })
 if($matchesFound.Count -ne 1){@{matchingDevices=$matchesFound.Count}|ConvertTo-Json -Compress;return}
 $match=$matchesFound[0]
 $caps=$match.Caps
 if($FlashUpdateDevice){
  [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
  try {
   if(Get-Process -Name DAOupdate -ErrorAction SilentlyContinue){throw 'ファームウェアを書き込む前に、DAOupdate.exeを閉じてください。'}
   $image=Read-UpdateImage
   $sent=[Ss001Deadzone]::FlashUpdate($match.Path,$image,$ExperimentalUpdate32.IsPresent)
   @{bytesSent=$sent}|ConvertTo-Json -Compress
  } catch {
   $failure=$_.Exception
   if($failure -is [System.Management.Automation.MethodInvocationException] -and $failure.InnerException){
    $failure=$failure.InnerException
   }
   @{error=$failure.Message}|ConvertTo-Json -Compress
  }
  return
 }
 @{matchingDevices=1;inputBytes=$caps[2];outputBytes=$caps[3];featureBytes=$caps[4]}|ConvertTo-Json -Compress
 return
}
if($TestTimingCodec){
 [Ss001Deadzone]::TestTimingCodec()
 'PASS: timing SET/GET codec, all 2001 gain values, CRC and bounds'
 return
}
if(($KeyboardField -ge 0) -ne ($KeyboardValue -ge 0) -or ($KeyboardField -eq 0 -and $KeyboardValue -gt 1)){throw 'Invalid keyboard field/value'}
if(($TimingField -ge 0) -ne ($TimingValue -ge 0)){throw 'Timing field and value must be supplied together'}
if((($TimingField -eq 1 -and $TimingValue -gt 500) -or ($TimingField -gt 1 -and $TimingValue -gt 255)) -or @(@($Pulses,$Gain,$ReverseDirection,$DigitalMode,$TimingField,$KeyboardField,$UsbMode) | Where-Object {$_ -ge 0}).Count -gt 1){throw 'Invalid settings request'}
if(($CheckRamRetention -or $SampleRam -or $MeasureScan -or $MonitorPhases) -and $TimingField -ge 0){throw 'Diagnostics must run independently of timing writes'}
function Wait-Ss001Settings($Handle, [int]$ExpectedPulses, [Nullable[int]]$ExpectedGain, [Nullable[int]]$ExpectedReverse, [Nullable[int]]$ExpectedDigital) {
 for($attempt=0;$attempt -lt 80;$attempt++){
  if($attempt -gt 0){Start-Sleep -Milliseconds 25}
  $readback=[Ss001Deadzone]::Read($Handle)
  if($null -ne $readback -and $readback[0] -eq $ExpectedPulses -and
     ($null -eq $ExpectedGain -or $readback[1] -eq $ExpectedGain) -and
     ($null -eq $ExpectedReverse -or $readback[3] -eq $ExpectedReverse) -and
     ($null -eq $ExpectedDigital -or $readback[4] -eq $ExpectedDigital)){
   return ,$readback
  }
 }
}
if($MonitorGamepad -or $ControlLed -ge 0){
 $gamepadPattern='(\\\\\?\\HID#VID_(?:1CCF&PID_1018|034C&PID_0368|FEED&PID_0000)[^\r\n]*)'
 $gamepads=@(& (Join-Path $env:SystemRoot 'System32\pnputil.exe') /enum-interfaces /enabled |
  Select-String $gamepadPattern | ForEach-Object {$_.Matches[0].Groups[1].Value.Trim()} |
  Where-Object {$_ -match '#\{4d1e55b2-f16f-11cf-88cb-001111000030\}$'} | Sort-Object -Unique)
 $matching=@(foreach($devicePath in $gamepads){
  $device=[Ss001Deadzone]::CreateFile($devicePath,0,3,[IntPtr]::Zero,3,0,[IntPtr]::Zero)
  try {
   if(!$device.IsInvalid){
    $isMatch=if($ControlLed -ge 0){[Ss001Deadzone]::HasGamepadLed($device)}else{[Ss001Deadzone]::IsGamepad($device)}
    if($isMatch){$devicePath}
   }
  } finally {$device.Dispose()}
 })
 if($matching.Count -eq 1){
  if($ControlLed -ge 0){[Ss001Deadzone]::ControlGamepadLed($matching[0],$ControlLed);return}
  $device=[Ss001Deadzone]::CreateFile($matching[0],2147483648L,3,[IntPtr]::Zero,3,0,[IntPtr]::Zero)
  try {if(!$device.IsInvalid){[Ss001Deadzone]::MonitorGamepad($device)}} finally {$device.Dispose()}
 }
 return
}
$pattern='(\\\\\?\\HID#VID_(?:1CCF&PID_(?:8048|1018)|034C&PID_0368|FEED&PID_0000)(?:&MI_00)?[^\r\n]*)'
$paths=@(& (Join-Path $env:SystemRoot 'System32\pnputil.exe') /enum-interfaces /enabled |
 Select-String $pattern | ForEach-Object {$_.Matches[0].Groups[1].Value.Trim()} |
 Where-Object {$_ -match '#\{4d1e55b2-f16f-11cf-88cb-001111000030\}$'} | Sort-Object -Unique)
$qualified=@(foreach($path in $paths){
 $handle=[Ss001Deadzone]::CreateFile($path,0,3,[IntPtr]::Zero,3,0,[IntPtr]::Zero)
 try {if(!$handle.IsInvalid -and [Ss001Deadzone]::Qualified($handle)){$path}} finally {$handle.Dispose()}
})
if($qualified.Count -ne 1){
 if($AllowStockStatus -and $qualified.Count -eq 0){
  $stock=@(foreach($path in ($paths | Where-Object {$_ -match 'VID_1CCF&PID_8048&MI_00#'})){
   $handle=[Ss001Deadzone]::CreateFile($path,0,3,[IntPtr]::Zero,3,0,[IntPtr]::Zero)
   try {if(!$handle.IsInvalid -and [Ss001Deadzone]::IsStock($handle)){$path}} finally {$handle.Dispose()}
  })
  if($stock.Count -eq 1){'{"stockMode":true}';return}
  if($paths.Count -eq 0){'{"error":"device","normalInterfacePresent":false}';return}
 }
 '{"error":"device"}';return
}
$handle=[Ss001Deadzone]::CreateFile($qualified[0],0,3,[IntPtr]::Zero,3,0,[IntPtr]::Zero)
try {
 if($handle.IsInvalid -or ![Ss001Deadzone]::Qualified($handle)){'{"error":"device"}';return}
 if($MonitorChatter){
  $failedReads=0
  while($true){
   $sample=[Ss001Deadzone]::ReadChatter($handle)
   if($null -eq $sample){
    $failedReads++
    if($failedReads -ge 10){[Console]::WriteLine('{"error":"chatter-read"}');return}
    Start-Sleep -Milliseconds 25
    continue
   }
   $failedReads=0
   [Console]::WriteLine([Convert]::ToBase64String($sample))
   Start-Sleep -Milliseconds 10
  }
 }
 if($MonitorPhases){
  if(@(@($Pulses,$Gain,$ReverseDirection,$DigitalMode,$TimingField,$KeyboardField,$UsbMode) |
      Where-Object {$_ -ge 0}).Count){throw 'Phase monitor is read-only'}
  $failedReads=0
  while($failedReads -lt 50){
   $phaseRead=[Ss001Deadzone]::Read($handle)
   if($null -ne $phaseRead -and $phaseRead[2] -ge 0){
    $failedReads=0
    [Console]::WriteLine($phaseRead[2])
   } else {
    $failedReads++
   }
   Start-Sleep -Milliseconds 25
  }
  return
 }
 $current=[Ss001Deadzone]::Read($handle)
 if($null -eq $current){'{"error":"read"}';return}
 if($CheckRamRetention){
  if($SampleRam -or $MeasureScan -or $MonitorPhases -or $Pulses -ge 0 -or $Gain -ge 0 -or $ReverseDirection -ge 0 -or $DigitalMode -ge 0){
   throw 'RAM retention must run independently of settings writes'
  }
  if([Ss001Deadzone]::RamPage($handle) -ne 0x81){'{"error":"REV9665-required"}';return}
  $mismatches=[Collections.Generic.HashSet[int]]::new()
  $samples=0
  foreach($seed in @(0x37,0xC2,0xAD)){
   $writeError=[Ss001Deadzone]::SendRamPattern($handle,$seed)
   if($writeError -ne 0){@{error='diagnostic-write';win32=$writeError}|ConvertTo-Json -Compress;return}
   for($i=0;$i -lt 40;$i++){
    Start-Sleep -Milliseconds 35
    $sample=[Ss001Deadzone]::ReadRam($handle)
    if($null -eq $sample){'{"error":"read"}';return}
    for($j=0;$j -lt $sample.Length;$j++){
     $offset=if($j -lt 21){0x60+$j}else{0x80+$j-21}
     if($sample[$j] -ne ($seed -bxor $offset)){[void]$mismatches.Add(0x8100+$offset)}
    }
    $samples++
   }
  }
  @{samples=$samples;bytes=49;patterns=3;mismatches=@($mismatches | Sort-Object | ForEach-Object {'0x{0:X4}' -f $_})}|ConvertTo-Json -Compress
  return
 }
 if($SampleRam){
  if($MeasureScan -or $MonitorPhases -or $Pulses -ge 0 -or $Gain -ge 0 -or $ReverseDirection -ge 0 -or $DigitalMode -ge 0){
   throw 'RAM sampling is read-only'
  }
  $page=[Ss001Deadzone]::RamPage($handle) * 256
  $first=[Ss001Deadzone]::ReadRam($handle)
  if($null -eq $first){'{"error":"REV9664-required"}';return}
  $changed=[bool[]]::new($first.Length)
  for($i=0;$i -lt 160;$i++){
   Start-Sleep -Milliseconds 30
   $sample=[Ss001Deadzone]::ReadRam($handle)
   if($null -eq $sample){'{"error":"read"}';return}
   for($j=0;$j -lt $sample.Length;$j++){if($sample[$j] -ne $first[$j]){$changed[$j]=$true}}
  }
  $addresses=@(for($i=0;$i -lt $first.Length;$i++){
   if($changed[$i]){
    if($i -lt 21){ '0x{0:X4}' -f ($page+0x60+$i) }
    else { '0x{0:X4}' -f ($page+0x80+$i-21) }
   }
  })
  @{samples=161;runtimeFirst=[BitConverter]::ToString($first,0,21);stagingFirst=[BitConverter]::ToString($first,21,28);changed=$addresses}|ConvertTo-Json -Compress
  return
 }
 if($MeasureScan){
  if($MonitorPhases -or $Pulses -ge 0 -or $Gain -ge 0 -or $ReverseDirection -ge 0 -or $DigitalMode -ge 0){
   throw 'Scan measurement is read-only'
  }
  if($current[5] -lt 0){'{"error":"unsupported-scan-measurement"}';return}
  $clock=[Diagnostics.Stopwatch]::StartNew()
  $previousCount=$current[5]
  $previousMs=0.0
  $elapsed=0.0
  $scans=0
  $used=0
  $skipped=0
  for($i=0;$i -lt 240;$i++){
   Start-Sleep -Milliseconds 20
   $before=$clock.Elapsed.TotalMilliseconds
   $current=[Ss001Deadzone]::Read($handle)
   $after=$clock.Elapsed.TotalMilliseconds
   if($null -eq $current -or $current[5] -lt 0){'{"error":"read"}';return}
   $midpoint=($before+$after)/2
   $interval=$midpoint-$previousMs
   $delta=($current[5]-$previousCount+256) % 256
   if($i -gt 0 -and $interval -lt 100 -and ($after-$before) -lt 30){
    $elapsed+=$interval
    $scans+=$delta
    $used++
   }else{$skipped++}
   $previousCount=$current[5]
   $previousMs=$midpoint
  }
  if($used -lt 200 -or $scans -lt 1){'{"error":"insufficient-scan-samples"}';return}
  @{scanCount=$scans;elapsedMs=$elapsed;periodMs=($elapsed/$scans);samples=$used;skipped=$skipped}|ConvertTo-Json -Compress
  return
 }
 if($Gain -ge 0 -and $current[1] -lt 0){'{"error":"device"}';return}
 if($ReverseDirection -ge 0 -and $current[3] -lt 0){'{"error":"unsupported-reverse"}';return}
 if($DigitalMode -ge 0 -and $current[4] -lt 0){'{"error":"unsupported-digital"}';return}
 if(@(@($Pulses,$Gain,$ReverseDirection,$DigitalMode) | Where-Object {$_ -ge 0}).Count -gt 1){throw 'Update one field at a time'}
 if($KeyboardField -ge 0 -and ($current.Length -lt 39 -or (22+$KeyboardField) -ge $current.Length -or $KeyboardValue -lt 0)){
  '{"error":"unsupported-keyboard"}';return
 }
 if($UsbMode -ge 0 -and $current.Length -ne 41){throw "Unsupported USB mode selection"}
 if($current.Length -ge 15){
  # Convert the legacy sensitivity request on the PC and reuse the fine-setting protocol.
  if($Gain -ge 0){
   $TimingField=0
   $TimingValue=$Gain*100
   $Gain=-1
  }
  # A mode change detaches this interface. The caller verifies the saved mode
  # and identity on a newly opened device.
  if($UsbMode -ge 0){
   if($current[40] -ne $UsbMode){
    $writeError=[Ss001Deadzone]::SendMode($handle,$UsbMode,$current[0])
    if($writeError -ne 0){@{error='write';win32=$writeError}|ConvertTo-Json -Compress;return}
   }
   '{"usbModeAccepted":true}';return
  }
  # Verify the complete settings snapshot.
  $expected=$current.Clone()
  if($KeyboardField -ge 0){$expected[22+$KeyboardField]=$KeyboardValue}
  if($TimingField -ge 0){
   if(6+$TimingField -ge $expected.Length){throw "Unsupported timing field"}
   $expected[6+$TimingField]=$TimingValue
   if($TimingField -eq 0){$expected[1]=[int][Math]::Floor($TimingValue/100)}
  }elseif($Pulses -ge 0){$expected[0]=$Pulses}
  elseif($ReverseDirection -ge 0){$expected[3]=$ReverseDirection}
  elseif($DigitalMode -ge 0){$expected[4]=$DigitalMode}
  $changed=$false
  for($i=0;$i -lt $expected.Length;$i++){if($i -ne 2 -and $current[$i] -ne $expected[$i]){$changed=$true;break}}
  if($changed){
   if($KeyboardField -ge 0){$writeError=[Ss001Deadzone]::SendKeyboard($handle,$KeyboardField,$KeyboardValue,$current[0])}
   elseif($TimingField -ge 0){$writeError=[Ss001Deadzone]::SendTiming($handle,$TimingField,$TimingValue,$current[0])}
   else{$writeError=[Ss001Deadzone]::Send($handle,$expected[0],$Gain,$ReverseDirection,$DigitalMode)}
   if($writeError -ne 0){@{error='write';win32=$writeError}|ConvertTo-Json -Compress;return}
   $verified=$false
   for($attempt=0;$attempt -lt 160;$attempt++){
    if($attempt -gt 0){Start-Sleep -Milliseconds 25}
    $current=[Ss001Deadzone]::Read($handle)
    if($null -eq $current -or $current.Length -ne $expected.Length){continue}
    $matches=$true
    for($i=0;$i -lt $expected.Length;$i++){if($i -ne 2 -and $current[$i] -ne $expected[$i]){$matches=$false;break}}
    if($matches){$verified=$true;break}
   }
   if(!$verified){'{"error":"unverified"}';return}
  }
  $result=@{defaultIdentity=($qualified[0] -match 'VID_034C&PID_0368');atomicHold=([Ss001Deadzone]::Revision($handle) -in @(0x9673,0x9674,0x9675));boardLed=([Ss001Deadzone]::Revision($handle) -in @(0x966d,0x966e,0x966f,0x9670,0x9671,0x9672,0x9673,0x9675));turntableLed=([Ss001Deadzone]::Revision($handle) -in @(0x966e,0x966f,0x9670,0x9671,0x9672,0x9673,0x9675));extendedHold=([Ss001Deadzone]::Revision($handle) -in @(0x966f,0x9670,0x9671,0x9672,0x9673,0x9674,0x9675));pulses=$current[0];gain=$current[1];sensorAB=$current[2];reverse=$current[3];digital=$current[4];persistent=[Ss001Deadzone]::Persistent($handle);gainMilli=$current[6];holdMs=$current[7];debounceMs=@($current[8..14])}
  if($current.Length -eq 41){$result.savedUsbMode=$current[40]}
  if($current.Length -ge 40){
   $result.delayMs=$current[39]
   $result.maxDelayMs=if([Ss001Deadzone]::Revision($handle) -in @(0x9672,0x9673,0x9674,0x9675)){100}else{50}
  }
  if($current.Length -ge 39){$result.keyboard=@($current[22..38])}
  if($current.Length -ge 22){$result.releaseMs=@($current[15..21])}
  $result|ConvertTo-Json -Compress
  return
 }
 if($TimingField -ge 0){'{"error":"unsupported-timing"}';return}
 $targetPulses=if($Pulses -ge 0){$Pulses}else{$current[0]}
 $targetGain=if($Gain -ge 0){$Gain}else{$current[1]}
 $targetReverse=if($ReverseDirection -ge 0){$ReverseDirection}else{$current[3]}
 $targetDigital=if($DigitalMode -ge 0){$DigitalMode}else{$current[4]}
 if($targetPulses -ne $current[0]){
  $writeError=[Ss001Deadzone]::Send($handle,$targetPulses,-1,-1,-1)
  if($writeError -ne 0){@{error="write";win32=$writeError}|ConvertTo-Json -Compress;return}
  $current=Wait-Ss001Settings $handle $targetPulses
  if($null -eq $current){'{"error":"unverified"}';return}
 }
 if($targetReverse -ne $current[3]){
  if($ReverseDirection -lt 0){'{"error":"unverified"}';return}
  $writeError=[Ss001Deadzone]::Send($handle,$targetPulses,-1,$targetReverse,-1)
  if($writeError -ne 0){@{error="write";win32=$writeError}|ConvertTo-Json -Compress;return}
  $current=Wait-Ss001Settings $handle $targetPulses -ExpectedReverse $targetReverse
  if($null -eq $current){'{"error":"unverified"}';return}
 }
 if($targetDigital -ne $current[4]){
  if($DigitalMode -lt 0){'{"error":"unverified"}';return}
  $writeError=[Ss001Deadzone]::Send($handle,$targetPulses,-1,-1,$targetDigital)
  if($writeError -ne 0){@{error="write";win32=$writeError}|ConvertTo-Json -Compress;return}
  $current=Wait-Ss001Settings $handle $targetPulses -ExpectedReverse $targetReverse -ExpectedDigital $targetDigital
  if($null -eq $current){'{"error":"unverified"}';return}
 }
 if($targetGain -ne $current[1]){
  # REV9653 can clear the runtime gain on a deadzone-only write.
  # Restore the previous gain through the separate gain command.
  $writeError=[Ss001Deadzone]::Send($handle,$targetPulses,$targetGain,-1,-1)
  if($writeError -ne 0){@{error="write";win32=$writeError}|ConvertTo-Json -Compress;return}
  $current=Wait-Ss001Settings $handle $targetPulses -ExpectedGain $targetGain -ExpectedReverse $targetReverse -ExpectedDigital $targetDigital
  if($null -eq $current){'{"error":"unverified"}';return}
 }
 $result=@{defaultIdentity=($qualified[0] -match 'VID_034C&PID_0368');atomicHold=([Ss001Deadzone]::Revision($handle) -in @(0x9673,0x9674,0x9675));boardLed=([Ss001Deadzone]::Revision($handle) -in @(0x966d,0x966e,0x966f,0x9670,0x9671,0x9672,0x9673,0x9675));turntableLed=([Ss001Deadzone]::Revision($handle) -in @(0x966e,0x966f,0x9670,0x9671,0x9672,0x9673,0x9675));extendedHold=([Ss001Deadzone]::Revision($handle) -in @(0x966f,0x9670,0x9671,0x9672,0x9673,0x9674,0x9675));pulses=$current[0];gain=$current[1];sensorAB=$current[2];reverse=$current[3];digital=$current[4];persistent=[Ss001Deadzone]::Persistent($handle)}
 if($current.Length -eq 15){$result.gainMilli=$current[6];$result.holdMs=$current[7];$result.debounceMs=@($current[8..14])}
 $result|ConvertTo-Json -Compress
} finally {$handle.Dispose()}

