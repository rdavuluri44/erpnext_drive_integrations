// TcDisk: the thin client's data partition (TC_DATA) read and written by its place on the disk, never as a Windows
// volume (P305, 20 December 2026). Used by install-thinclient.ps1 and boot-guard.ps1 (Add-Type -Path).
//
// Why: BitLocker (device encryption, a policy that encrypts every fixed data drive, or a person) can only encrypt a
// volume Windows' mount manager knows. Only a basic data partition is one (Microsoft: PARTITION_INFORMATION_GPT, "Only
// partitions of this type can be assigned drive letters, receive volume GUID paths ... and be enumerated by
// FindFirstVolume"). TC_DATA is made with systemd-boot's XBOOTLDR type from the start and keeps it, so it never is one;
// its partition device (\Device\HarddiskN\PartitionM) still exists, and Windows' FAT driver reads and writes files on
// it through \\?\GLOBALROOT paths. Windows cannot format such a partition (format.exe refuses the path), so
// FormatFat32 writes the FAT32 file system itself (Microsoft's FAT specification); the Windows virtual PC's copy passed
// Linux's fsck.fat. Written with AI assistance (Claude Code).
using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32.SafeHandles;

public static class TcDisk {
  [DllImport("kernel32", CharSet = CharSet.Unicode, SetLastError = true)]
  static extern SafeFileHandle CreateFileW(string name, uint access, uint share, IntPtr sa, uint disp, uint flags, IntPtr tmpl);
  [DllImport("kernel32", SetLastError = true)]
  static extern bool DeviceIoControl(SafeFileHandle h, uint code, IntPtr inBuf, int inLen, IntPtr outBuf, int outLen, out int ret, IntPtr ov);
  [DllImport("kernel32", CharSet = CharSet.Unicode, SetLastError = true)]
  static extern bool GetVolumeInformationW(string root, StringBuilder name, int nl, out uint serial, out uint maxc, out uint flags, StringBuilder fs, int fl);
  [DllImport("kernel32", CharSet = CharSet.Unicode, SetLastError = true)]
  static extern bool GetDiskFreeSpaceExW(string d, out ulong avail, out ulong total, out ulong free);

  const uint IOCTL_DISK_GET_PARTITION_INFO_EX = 0x70048;
  const uint IOCTL_DISK_GET_DRIVE_GEOMETRY_EX = 0x700A0;
  const uint FSCTL_LOCK_VOLUME = 0x90018;
  const uint FSCTL_UNLOCK_VOLUME = 0x9001C;
  const uint FSCTL_DISMOUNT_VOLUME = 0x90020;
  const uint GENERIC_READ = 0x80000000, GENERIC_WRITE = 0x40000000, SHARE_RW = 3, OPEN_EXISTING = 3;
  const uint NO_BUFFERING = 0x20000000, WRITE_THROUGH = 0x80000000;

  // The partition's device as Windows' partition manager names it. A partition that is not a volume Windows mounts
  // (systemd-boot's XBOOTLDR type) still has this device, and Windows' FAT driver reads and writes it through it.
  public static string Device(int disk, int n) { return @"\\?\GLOBALROOT\Device\Harddisk" + disk + @"\Partition" + n; }
  static SafeFileHandle Open(string dev, uint access) {
    string name = dev.StartsWith(@"\\?\GLOBALROOT") ? @"\\." + dev.Substring(3) : dev;
    SafeFileHandle h = CreateFileW(name, access, SHARE_RW, IntPtr.Zero, OPEN_EXISTING, 0, IntPtr.Zero);
    if (h.IsInvalid) throw new IOException("cannot open " + dev + " (error " + Marshal.GetLastWin32Error() + ")");
    return h;
  }
  // offset|length|gpt type of the partition behind the device, from the partition manager itself.
  public static string Info(string dev) {
    using (SafeFileHandle h = Open(dev, 0)) {
      IntPtr buf = Marshal.AllocHGlobal(4096);
      try {
        int ret;
        if (!DeviceIoControl(h, IOCTL_DISK_GET_PARTITION_INFO_EX, IntPtr.Zero, 0, buf, 4096, out ret, IntPtr.Zero))
          throw new IOException("partition information of " + dev + ": error " + Marshal.GetLastWin32Error());
        int style = Marshal.ReadInt32(buf, 0);
        long start = Marshal.ReadInt64(buf, 8), len = Marshal.ReadInt64(buf, 16);
        string type = "";
        if (style == 1) { byte[] g = new byte[16]; Marshal.Copy(buf + 32, g, 0, 16); type = new Guid(g).ToString("B"); }
        return start + "|" + len + "|" + type;
      } finally { Marshal.FreeHGlobal(buf); }
    }
  }
  // The device of the partition that starts at this byte offset on this disk: '' when there is none. Found by its place
  // (the partition manager's own offset), never by a number taken from elsewhere.
  public static string Find(int disk, long offset) {
    string found = "";
    for (int n = 1; n <= 128; n++) {
      string dev = Device(disk, n), info;
      try { info = Info(dev); } catch (IOException) { continue; }
      if (long.Parse(info.Split('|')[0]) != offset) continue;
      if (found != "") throw new IOException("LAYOUT: two partition devices at offset " + offset);
      found = dev;
    }
    return found;
  }
  // label|serial (8 hex digits)|file system|total bytes|free bytes, from Windows' file system on the device.
  public static string Volume(string dev) {
    string root = dev.TrimEnd('\\') + @"\";
    StringBuilder name = new StringBuilder(261), fs = new StringBuilder(261);
    uint serial, maxc, flags;
    if (!GetVolumeInformationW(root, name, 261, out serial, out maxc, out flags, fs, 261))
      throw new IOException("no readable file system on " + dev + " (error " + Marshal.GetLastWin32Error() + ")");
    ulong avail, total, free;
    if (!GetDiskFreeSpaceExW(root, out avail, out total, out free)) { avail = 0; total = 0; }
    return name + "|" + serial.ToString("X8") + "|" + fs + "|" + total + "|" + avail;
  }
  // The first 512 bytes of the partition, read raw (BitLocker's header "-FVE-FS-" shows there).
  public static byte[] Head(string dev) {
    using (SafeFileHandle h = Open(dev, GENERIC_READ))
    using (FileStream f = new FileStream(h, FileAccess.Read, 4096, false)) {
      byte[] b = new byte[4096]; int got = 0;
      while (got < b.Length) { int r = f.Read(b, got, b.Length - got); if (r <= 0) break; got += r; }
      byte[] head = new byte[512]; Array.Copy(b, head, Math.Min(512, got)); return head;
    }
  }
  public static bool BitLocker(string dev) {
    byte[] b = Head(dev);
    return Encoding.ASCII.GetString(b, 3, 8) == "-FVE-FS-";
  }
  static int SectorSize(string dev) {
    using (SafeFileHandle h = Open(dev, 0)) {
      IntPtr buf = Marshal.AllocHGlobal(1024);
      try {
        int ret;
        if (!DeviceIoControl(h, IOCTL_DISK_GET_DRIVE_GEOMETRY_EX, IntPtr.Zero, 0, buf, 1024, out ret, IntPtr.Zero)) return 512;
        int s = Marshal.ReadInt32(buf, 20);
        return (s == 512 || s == 4096) ? s : 512;
      } finally { Marshal.FreeHGlobal(buf); }
    }
  }
  static void Put16(byte[] b, int at, int v) { b[at] = (byte)v; b[at + 1] = (byte)(v >> 8); }
  static void Put32(byte[] b, int at, uint v) { for (int i = 0; i < 4; i++) b[at + i] = (byte)(v >> (8 * i)); }

  // A FAT32 file system on the whole partition behind dev, written raw (Microsoft's FAT specification: 32 reserved
  // sectors, two FATs, the root directory at cluster 2), with the label as the volume's label. Only a partition with
  // no file system Windows reads may be formatted: anything else is refused. Returns the serial (8 hex digits).
  public static string FormatFat32(string dev, long expectOffset, long expectLength, string label, uint serial) {
    string[] info = Info(dev).Split('|');
    if (long.Parse(info[0]) != expectOffset || long.Parse(info[1]) != expectLength)
      throw new IOException("LAYOUT: the partition device reports " + info[0] + "+" + info[1] + ", not " + expectOffset + "+" + expectLength + ": not formatted.");
    bool readable = true;
    try { Volume(dev); } catch (IOException) { readable = false; }
    if (readable) throw new IOException("the partition already has a file system: not formatted.");
    int bps = SectorSize(dev);
    long totSec = expectLength / bps;
    if (totSec > uint.MaxValue) throw new IOException("the partition is too large for FAT32");
    long bytes = expectLength;
    int clusterBytes = bytes <= 260L * 1024 * 1024 ? 512 : bytes <= 8L * 1024 * 1024 * 1024 ? 4096 : bytes <= 16L * 1024 * 1024 * 1024 ? 8192 : 16384;
    if (clusterBytes < bps) clusterBytes = bps;
    int spc = clusterBytes / bps;
    int rsvd = 32, nfats = 2;
    long fatSz = 1;
    while (true) {
      long clusters = (totSec - rsvd - nfats * fatSz) / spc;
      long need = ((clusters + 2) * 4 + bps - 1) / bps;
      if (need <= fatSz) break;
      fatSz = need;
    }
    long count = (totSec - rsvd - nfats * fatSz) / spc;
    if (count < 65525) throw new IOException("the partition is too small for FAT32");
    byte[] boot = new byte[bps];
    boot[0] = 0xEB; boot[1] = 0x58; boot[2] = 0x90;
    Encoding.ASCII.GetBytes("MSWIN4.1").CopyTo(boot, 3);
    Put16(boot, 11, bps); boot[13] = (byte)spc; Put16(boot, 14, rsvd); boot[16] = (byte)nfats;
    boot[21] = 0xF8; Put16(boot, 24, 63); Put16(boot, 26, 255);
    Put32(boot, 28, (uint)(expectOffset / bps)); Put32(boot, 32, (uint)totSec);
    Put32(boot, 36, (uint)fatSz); Put32(boot, 44, 2); Put16(boot, 48, 1); Put16(boot, 50, 6);
    boot[64] = 0x80; boot[66] = 0x29; Put32(boot, 67, serial);
    string lab = (label.ToUpperInvariant() + "           ").Substring(0, 11);
    Encoding.ASCII.GetBytes(lab).CopyTo(boot, 71);
    Encoding.ASCII.GetBytes("FAT32   ").CopyTo(boot, 82);
    boot[510] = 0x55; boot[511] = 0xAA;
    byte[] fsinfo = new byte[bps];
    Put32(fsinfo, 0, 0x41615252); Put32(fsinfo, 484, 0x61417272);
    Put32(fsinfo, 488, (uint)(count - 1)); Put32(fsinfo, 492, 3); Put32(fsinfo, 508, 0xAA550000);
    byte[] third = new byte[bps]; third[510] = 0x55; third[511] = 0xAA;
    byte[] fat0 = new byte[bps];
    Put32(fat0, 0, 0x0FFFFFF8); Put32(fat0, 4, 0x0FFFFFFF); Put32(fat0, 8, 0x0FFFFFFF);
    byte[] root = new byte[clusterBytes];
    Encoding.ASCII.GetBytes(lab).CopyTo(root, 0); root[11] = 0x08;
    using (SafeFileHandle h = Open(dev, GENERIC_READ | GENERIC_WRITE)) {
      int ret;
      if (!DeviceIoControl(h, FSCTL_LOCK_VOLUME, IntPtr.Zero, 0, IntPtr.Zero, 0, out ret, IntPtr.Zero))
        throw new IOException("the partition could not be locked for the format (error " + Marshal.GetLastWin32Error() + ")");
      DeviceIoControl(h, FSCTL_DISMOUNT_VOLUME, IntPtr.Zero, 0, IntPtr.Zero, 0, out ret, IntPtr.Zero);
        FileStream f = new FileStream(h, FileAccess.ReadWrite, bps, false);
        try {
          byte[] zero = new byte[1024 * 1024];
          long sysEnd = (long)(rsvd + nfats * fatSz) * bps + clusterBytes;   // reserved area, both FATs, the root cluster
          f.Position = 0;
          for (long at = 0; at < sysEnd; at += zero.Length) f.Write(zero, 0, (int)Math.Min(zero.Length, sysEnd - at));
          foreach (int at in new int[] { 0, 6 }) {
            f.Position = (long)at * bps; f.Write(boot, 0, bps); f.Write(fsinfo, 0, bps); f.Write(third, 0, bps);
          }
          for (int i = 0; i < nfats; i++) { f.Position = (long)(rsvd + i * fatSz) * bps; f.Write(fat0, 0, bps); }
          f.Position = (long)(rsvd + nfats * fatSz) * bps; f.Write(root, 0, root.Length);
          f.Flush(true);
          DeviceIoControl(h, FSCTL_UNLOCK_VOLUME, IntPtr.Zero, 0, IntPtr.Zero, 0, out ret, IntPtr.Zero);
        } finally { f.Dispose(); }   // closing the handle also ends the lock
    }
    return serial.ToString("X8");
  }
}
