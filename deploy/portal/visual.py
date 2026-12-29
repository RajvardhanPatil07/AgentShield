"""Compare reviewed, masked portal captures from the same Chromium version."""

import base64
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright


def compare(reference, candidate):
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        for name in ("overview", "first-run"):
            for size in (390, 1440):
                filename = f"{name}-{size}.png"
                images = [
                    "data:image/png;base64,"
                    + base64.b64encode((folder / filename).read_bytes()).decode()
                    for folder in (reference, candidate)
                ]
                difference = page.evaluate(
                    """async srcs=>{
                  const images=await Promise.all(srcs.map(async src=>{const img=new Image();img.src=src;await img.decode();return img}));
                  const {width,height}=images[0];
                  if(images[1].width!==width||images[1].height!==height)return 1;
                  const canvas=document.createElement("canvas");
                  canvas.width=width;canvas.height=height;
                  const ctx=canvas.getContext("2d");
                  const [a,b]=images.map(img=>{ctx.drawImage(img,0,0);return ctx.getImageData(0,0,width,height).data});
                  let n=0;
                  for(let i=0;i<a.length;i+=4)if(Math.max(Math.abs(a[i]-b[i]),Math.abs(a[i+1]-b[i+1]),Math.abs(a[i+2]-b[i+2]))>32)n++;
                  return n/(width*height);
                }""",
                    images,
                )
                print(filename, f"{difference:.3%} changed")
                if difference > 0.01:
                    raise ValueError(f"Review {filename} before accepting this visual change")
        browser.close()


if __name__ == "__main__":
    compare(Path(sys.argv[1]), Path(sys.argv[2]))
