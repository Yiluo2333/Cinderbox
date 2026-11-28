"""Exhaustive scalar-fold and ordering differential against local .NET 10.

Runs only newly written standard-library probes, never the original managed APK.
Production CloudTheme is executed with the theme test's Android API doubles.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

from test_cloud_theme import JAVA, ROOT, SOURCE, STUBS


BUILD = ROOT / "build/theme-validation/ordinal-validation"
DOTNET = ROOT.parent / ".tools/dotnet/dotnet.exe"

CSHARP = r'''using System.Text;using System.Runtime.InteropServices;
var cases=new HashSet<string>(StringComparer.Ordinal);
int changed=0;
using(var writer=new BinaryWriter(File.Open(Path.Combine(args[0],"scalar-fold.bin"),FileMode.Create))) {
 for(int cp=0;cp<=0x10ffff;cp++) {
  int result=cp;
  if(cp<0xd800||cp>0xdfff) {
   string original=char.ConvertFromUtf32(cp),upper=original.ToUpperInvariant();
   if(original!=upper&&StringComparer.OrdinalIgnoreCase.Equals(original,upper)) {
    if(upper.EnumerateRunes().Count()!=1)throw new Exception("expanding fold");
    result=char.ConvertToUtf32(upper,0);changed++;cases.Add(original);cases.Add(upper);
   }
  }
  writer.Write(result);
 }
}
foreach(int cp in new[]{0x49,0x69,0x131,0x130,0x17f,0x53,0x73,0x212a,0x4b,0x6b,0xa7c7,0xa7c8,0xa7c9,0xa7ca,0xa7f5,0xa7f6,0xd7ff,0xe000,0xffff,0x10000,0x10400,0x10428,0x10ffff})cases.Add(char.ConvertFromUtf32(cp));
foreach(string value in cases.ToArray()) {cases.Add("i"+value+"Z");cases.Add(value+"i");cases.Add("\u212a"+value+"\u0131");}
var ordered=cases.ToList();ordered.Sort((a,b)=>{int result=StringComparer.OrdinalIgnoreCase.Compare(a,b);return result!=0?result:StringComparer.Ordinal.Compare(a,b);});
using(var writer=new StreamWriter(Path.Combine(args[0],"order.tsv"),false,new UTF8Encoding(false))) {
 int group=0;string? previous=null;
 foreach(string value in ordered){if(previous!=null&&!StringComparer.OrdinalIgnoreCase.Equals(previous,value))group++;writer.WriteLine(group+"\t"+Convert.ToBase64String(Encoding.UTF8.GetBytes(value)));previous=value;}
}
Console.WriteLine("NET GOLDEN: runtime="+Environment.Version+"; OS="+RuntimeInformation.OSDescription+"; scalarMappings="+changed+"; orderNames="+ordered.Count);
'''

HARNESS = r'''package com.sync.cinderbox.cloud;
import java.lang.reflect.*;import java.nio.*;import java.nio.charset.StandardCharsets;import java.nio.file.*;import java.util.*;
public class CloudThemeOrdinalTest {
 public static void main(String[] args)throws Exception {
  Method fold=CloudTheme.class.getDeclaredMethod("foldOrdinal",String.class);fold.setAccessible(true);
  Method compare=CloudTheme.class.getDeclaredMethod("ordinalIgnoreCase",String.class,String.class);compare.setAccessible(true);
  ByteBuffer golden=ByteBuffer.wrap(Files.readAllBytes(Path.of(args[0],"scalar-fold.bin"))).order(ByteOrder.LITTLE_ENDIAN);
  int scalarChecks=0;
  for(int cp=0;cp<=0x10ffff;cp++) {
   int expected=golden.getInt();if(cp>=0xd800&&cp<=0xdfff)continue;
   String actual=(String)fold.invoke(null,new String(Character.toChars(cp)));
   if(actual.codePointCount(0,actual.length())!=1||actual.codePointAt(0)!=expected)throw new AssertionError("scalar fold U+"+Integer.toHexString(cp)+" -> "+Integer.toHexString(actual.codePointAt(0))+" expected "+Integer.toHexString(expected));
   scalarChecks++;
  }
  String previous=null;int previousGroup=-1,orderChecks=0,names=0;
  for(String line:Files.readAllLines(Path.of(args[0],"order.tsv"),StandardCharsets.UTF_8)) {
   int tab=line.indexOf('\t'),group=Integer.parseInt(line.substring(0,tab));String value=new String(Base64.getDecoder().decode(line.substring(tab+1)),StandardCharsets.UTF_8);
   if(previous!=null){int result=(Integer)compare.invoke(null,previous,value);if(group==previousGroup?result!=0:result>=0)throw new AssertionError("order/equivalence group "+group+" after "+previousGroup);orderChecks++;}
   previous=value;previousGroup=group;names++;
  }
  System.out.println("PASS CloudThemeOrdinal: "+scalarChecks+" scalar folds, "+orderChecks+" ordering/equivalence assertions, "+names+" .NET-sorted names");
 }
}
'''


def run(command):
    process = subprocess.run(list(map(str, command)), cwd=ROOT, capture_output=True)
    text = process.stdout.decode("utf-8", errors="replace")
    errors = process.stderr.decode("utf-8", errors="replace")
    print(text, end="")
    if errors:
        print(errors, end="", file=sys.stderr)
    if process.returncode:
        raise subprocess.CalledProcessError(process.returncode, command)
    return text


def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    (BUILD / "Ordinal.csproj").write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net10.0</TargetFramework><ImplicitUsings>enable</ImplicitUsings><Nullable>enable</Nullable></PropertyGroup></Project>', encoding="utf-8")
    (BUILD / "Program.cs").write_text(CSHARP, encoding="utf-8")
    golden_output = run([DOTNET, "run", "--project", BUILD / "Ordinal.csproj", "--verbosity", "quiet", "--", BUILD])
    src = BUILD / "src"
    for relative, text in STUBS.items():
        target = src / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    target = src / "com/sync/cinderbox/cloud/CloudThemeOrdinalTest.java"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(HARNESS, encoding="utf-8")
    run([JAVA / "javac.exe", "--release", "11", "-encoding", "UTF-8", "-d", BUILD / "classes", SOURCE, *sorted(src.rglob("*.java"))])
    output = run([JAVA / "java.exe", "-cp", BUILD / "classes", "com.sync.cinderbox.cloud.CloudThemeOrdinalTest", BUILD])
    match = re.search(r"PASS CloudThemeOrdinal: (\d+) scalar folds, (\d+) ordering/equivalence assertions, (\d+) .NET-sorted names", output)
    if not match:
        raise RuntimeError("Missing ordinal success summary")
    result = {"exitCode": 0, "scalarFolds": int(match[1]), "orderingAssertions": int(match[2]), "sortedNames": int(match[3]), "goldenRuntime": golden_output.strip(), "sourceSha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(), "goldenSha256": {name: hashlib.sha256((BUILD / name).read_bytes()).hexdigest() for name in ["scalar-fold.bin", "order.tsv"]}, "scope": "All Unicode scalar folds on the provided Java17 runtime and current .NET10 standard library, plus .NET OrdinalIgnoreCase scalar order/equivalence corpus; no original managed code execution and no Android device execution."}
    (BUILD / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
