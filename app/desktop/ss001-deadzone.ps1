param([ValidateRange(-1,50)][int]$Pulses=-1,[ValidateRange(-1,20)][int]$Gain=-1,[switch]$MonitorPhases,[ValidateRange(-1,1)][int]$ReverseDirection=-1,[ValidateRange(-1,1)][int]$DigitalMode=-1,[switch]$MeasureScan,[switch]$SampleRam,[switch]$TestTimingCodec,[switch]$CheckRamRetention,[ValidateRange(-1,8)][int]$TimingField=-1,[ValidateRange(-1,2000)][int]$TimingValue=-1)
$ErrorActionPreference='Stop'
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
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
 public static bool Qualified(SafeFileHandle h){
  var a=new Attr();a.Size=Marshal.SizeOf(typeof(Attr));
  if(!HidD_GetAttributes(h,ref a))return false;
  if(a.VersionNumber==0x9669 || a.VersionNumber==0x966a){
   if(!((a.VendorID==0xfeed && a.ProductID==0) || (a.VendorID==0x1ccf && a.ProductID==0x1018)))return false;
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
  if(a.VersionNumber==0x9667 || a.VersionNumber==0x9668 || a.VersionNumber==0x9669 || a.VersionNumber==0x966a){
    bool hasMode=a.VersionNumber==0x9669 || a.VersionNumber==0x966a;
   var timing=ParseTimingFields(b,hasMode);
    if(hasMode && (b[20]!=1 || b[21]!=1 || a.VendorID!=0x1ccf || a.ProductID!=0x1018))return null;
   if(timing==null || timing[0]/100!=gain)return null;
    var values=new int[15];
   values[0]=b[5];values[1]=gain;values[2]=phases;values[3]=reverse;values[4]=digital;values[5]=-1;
   Array.Copy(timing,0,values,6,timing.Length);
   return values;
  }
  int scanCount=a.VersionNumber>=0x9663 ? b[10] : -1;
  int paddingStart=a.VersionNumber>=0x9664 ? 60 : scanCount>=0 ? 11 : digital>=0 ? 10 : reverse>=0 ? 9 : phases>=0 ? 8 : gain>=0 ? 7 : 6;
  for(int i=paddingStart;i<b.Length;i++)if(b[i]!=0)return null;
  return new int[]{b[5],gain,phases,reverse,digital,scanCount};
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
 public static int SendTiming(SafeFileHandle h,int field,int value,int pulses) {
  var a=new Attr();a.Size=Marshal.SizeOf(typeof(Attr));
  if(!HidD_GetAttributes(h,ref a) || (a.VersionNumber!=0x9667 && a.VersionNumber!=0x9668 && a.VersionNumber!=0x9669 && a.VersionNumber!=0x966a))return 87;
  var b=BuildTimingFrame(field,value,pulses);
  return HidD_SetFeature(h,b,b.Length) ? 0 : Marshal.GetLastWin32Error();
 }
 public static byte[] BuildTimingFrame(int field,int value,int pulses) {
  if(field<0 || field>8 || value<0 || value>(field==0?2000:255) || pulses<0 || pulses>50)
   throw new ArgumentOutOfRangeException("field or value");
  var frame=CreateSettingsFrame(pulses);
  frame[7]=0x54;frame[8]=(byte)field;frame[17]=(byte)value;frame[18]=(byte)(value>>8);
  FinishSettingsFrame(frame);
  return frame;
 }
 public static int[] ParseTimingFields(byte[] b,bool hasMode=false) {
  if(b==null || b.Length!=65 || b[0]!=0 || b[1]!=0x44 || b[2]!=0x5a ||
     b[3]!=0x50 || b[4]!=0x31 || b[5]>50 || b[6]>20 || b[7]>3 || b[8]>1 || b[9]>1)return null;
  if(hasMode && (b[20]>1 || b[21]>1))return null;
  for(int i=hasMode?22:20;i<b.Length;i++)if(b[i]!=0)return null;
  int gain=b[10]|(b[11]<<8);
  if(gain>2000)return null;
  var timings=new int[9];
  timings[0]=gain;
  for(int i=1;i<timings.Length;i++)timings[i]=b[11+i];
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
  try { BuildTimingFrame(7,256,0);throw new InvalidOperationException("out-of-range timing accepted"); }
  catch(ArgumentOutOfRangeException) {}
 }

}
"@
if($TestTimingCodec){
 [Ss001Deadzone]::TestTimingCodec()
 'PASS: timing SET/GET codec, all 2001 gain values, CRC and bounds'
 return
}
if(($TimingField -ge 0) -ne ($TimingValue -ge 0)){throw 'Timing field and value must be supplied together'}
if(($TimingField -gt 0 -and $TimingValue -gt 255) -or @(@($Pulses,$Gain,$ReverseDirection,$DigitalMode,$TimingField) | Where-Object {$_ -ge 0}).Count -gt 1){throw 'Invalid settings request'}
if(($CheckRamRetention -or $SampleRam -or $MeasureScan -or $MonitorPhases) -and $TimingField -ge 0){throw 'Diagnostics must run independently of timing writes'}
function Wait-Ss001Settings($Handle, [int]$ExpectedPulses, [Nullable[int]]$ExpectedGain, [Nullable[int]]$ExpectedReverse, [Nullable[int]]$ExpectedDigital) {
 for($attempt=0;$attempt -lt 20;$attempt++){
  Start-Sleep -Milliseconds 100
  $readback=[Ss001Deadzone]::Read($Handle)
  if($null -ne $readback -and $readback[0] -eq $ExpectedPulses -and
     ($null -eq $ExpectedGain -or $readback[1] -eq $ExpectedGain) -and
     ($null -eq $ExpectedReverse -or $readback[3] -eq $ExpectedReverse) -and
     ($null -eq $ExpectedDigital -or $readback[4] -eq $ExpectedDigital)){
   return ,$readback
  }
 }
}
$pattern='(\\\\\?\\HID#VID_(?:1CCF&PID_(?:8048|1018)|FEED&PID_0000)(?:&MI_00)?[^\r\n]*)'
$paths=@(& (Join-Path $env:SystemRoot 'System32\pnputil.exe') /enum-interfaces /enabled |
 Select-String $pattern | ForEach-Object {$_.Matches[0].Groups[1].Value.Trim()} |
 Where-Object {$_ -match '#\{4d1e55b2-f16f-11cf-88cb-001111000030\}$'} | Sort-Object -Unique)
$qualified=@(foreach($path in $paths){
 $handle=[Ss001Deadzone]::CreateFile($path,0,3,[IntPtr]::Zero,3,0,[IntPtr]::Zero)
 try {if(!$handle.IsInvalid -and [Ss001Deadzone]::Qualified($handle)){$path}} finally {$handle.Dispose()}
})
if($qualified.Count -ne 1){'{"error":"device"}';return}
$handle=[Ss001Deadzone]::CreateFile($qualified[0],0,3,[IntPtr]::Zero,3,0,[IntPtr]::Zero)
try {
 if($handle.IsInvalid -or ![Ss001Deadzone]::Qualified($handle)){'{"error":"device"}';return}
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
 if($MonitorPhases){
  if($Pulses -ge 0 -or $Gain -ge 0 -or $ReverseDirection -ge 0 -or $DigitalMode -ge 0){throw 'Phase monitor is read-only'}
  while($null -ne $current -and $current[2] -ge 0){
   [Console]::WriteLine($current[2])
   Start-Sleep -Milliseconds 25
   $current=[Ss001Deadzone]::Read($handle)
  }
  return
 }
 if($Gain -ge 0 -and $current[1] -lt 0){'{"error":"device"}';return}
 if($ReverseDirection -ge 0 -and $current[3] -lt 0){'{"error":"unsupported-reverse"}';return}
 if($DigitalMode -ge 0 -and $current[4] -lt 0){'{"error":"unsupported-digital"}';return}
 if(@(@($Pulses,$Gain,$ReverseDirection,$DigitalMode) | Where-Object {$_ -ge 0}).Count -gt 1){throw 'Update one field at a time'}
 if($current.Length -ge 15){
  # Convert the legacy sensitivity request on the PC and reuse the fine-setting protocol.
  if($Gain -ge 0){
   $TimingField=0
   $TimingValue=$Gain*100
   $Gain=-1
  }
  # Verify the complete settings snapshot.
  $expected=$current.Clone()
  if($TimingField -ge 0){
   $expected[6+$TimingField]=$TimingValue
   if($TimingField -eq 0){$expected[1]=[int][Math]::Floor($TimingValue/100)}
  }elseif($Pulses -ge 0){$expected[0]=$Pulses}
  elseif($ReverseDirection -ge 0){$expected[3]=$ReverseDirection}
  elseif($DigitalMode -ge 0){$expected[4]=$DigitalMode}
  $changed=$false
  for($i=0;$i -lt $expected.Length;$i++){if($i -ne 2 -and $current[$i] -ne $expected[$i]){$changed=$true;break}}
  if($changed){
   if($TimingField -ge 0){$writeError=[Ss001Deadzone]::SendTiming($handle,$TimingField,$TimingValue,$current[0])}
   else{$writeError=[Ss001Deadzone]::Send($handle,$expected[0],$Gain,$ReverseDirection,$DigitalMode)}
   if($writeError -ne 0){@{error='write';win32=$writeError}|ConvertTo-Json -Compress;return}
   $verified=$false
   for($attempt=0;$attempt -lt 40;$attempt++){
    Start-Sleep -Milliseconds 100
    $current=[Ss001Deadzone]::Read($handle)
    if($null -eq $current -or $current.Length -ne $expected.Length){continue}
    $matches=$true
    for($i=0;$i -lt $expected.Length;$i++){if($i -ne 2 -and $current[$i] -ne $expected[$i]){$matches=$false;break}}
    if($matches){$verified=$true;break}
   }
   if(!$verified){'{"error":"unverified"}';return}
  }
  $result=@{pulses=$current[0];gain=$current[1];sensorAB=$current[2];reverse=$current[3];digital=$current[4];persistent=[Ss001Deadzone]::Persistent($handle);gainMilli=$current[6];holdMs=$current[7];debounceMs=@($current[8..14])}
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
 $result=@{pulses=$current[0];gain=$current[1];sensorAB=$current[2];reverse=$current[3];digital=$current[4];persistent=[Ss001Deadzone]::Persistent($handle)}
 if($current.Length -eq 15){$result.gainMilli=$current[6];$result.holdMs=$current[7];$result.debounceMs=@($current[8..14])}
 $result|ConvertTo-Json -Compress
} finally {$handle.Dispose()}

