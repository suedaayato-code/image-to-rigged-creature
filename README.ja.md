# image-to-rigged-creature

[English](README.md)

AI で描いた 1 枚の絵から、**骨・テクスチャ・アニメ付きの生き物**（FBX）を Blender のスクリプトで作る。
**画面用メモリ 8GB の GPU** の Windows PC で動く。

```
絵        ->  形       ->  骨       ->  色          ->  動き
FLUX.1       TripoSG      Blender      Blender         Blender
schnell      (MIT)        fit_1〜3     tex_1_bake      anim_1 / anim_2
```

- 2 本足（ラプトル）と、4 本足＋翼（ドラゴン）の見本を [`examples/`](examples/) に入れてある
- 生き物ごとの数値（関節・脚の比率・皮の色・鱗の大きさ・動きの速さ）はすべて 1 つの JSON（`<名前>_fit.json`）に置く。新しい生き物は、コードでなく JSON を書けば作れる
- すべて手元で動く。モデルの重みは**入っていない**。それぞれの公式の場所から各自で取る（[THIRD_PARTY.md](THIRD_PARTY.md)）
- 出来上がるのは FBX 1 つ（骨入りメッシュ＋全部の動き）と PNG のテクスチャ（BaseColor・Normal・Roughness、必要なら Emissive）。Unreal Engine への取り込みは [`optional/unreal/`](optional/unreal/README.md) に手順だけ書いた

状態：v0.1.0。いくつかの生き物を作ったスクリプトを、初めて公開用にまとめた版。粗い所がある。

## 作例

_手元で作ったときの見本の絵（粘土の絵・色を塗った絵・アニメの一覧）をここに足す予定。_

## 要る物

| 物 | 版・メモ | 使う段 |
|---|---|---|
| Windows 10/11 | 下のコマンドは PowerShell | 全部 |
| NVIDIA の GPU（VRAM 8GB） | RTX 3070（8GB）で確かめた | 1・2・4a |
| [Blender](https://www.blender.org/download/) | 5.3（zip を展開するだけでよい） | 3〜5 |
| [ComfyUI の Windows ポータブル版](https://github.com/comfyanonymous/ComfyUI/releases) | 追加部品 [ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) を入れる | 1・4a・(1')・(2') |
| [TripoSG](https://github.com/VAST-AI-Research/TripoSG) | コードと重み。ComfyUI の Python で動かす | 2 |
| Python 3.10 以上（numpy・Pillow） | `img_sheet`・`skin_1_prep` 用。どの Python でもよい | 1・4a |

8GB の GPU でのおおよその時間：FLUX の絵 1 枚 約 10 秒、TripoSG の形 約 1 分（octree の深さ 9）、2K のテクスチャ一式の焼き込み 数分、アニメ 1 分弱。

モデルの置き場所・TripoSG の部品の入れ方は英語版 README の「Models to download」にコマンドごと書いた。要点：
- FLUX.1 schnell の GGUF（`flux1-schnell-Q4_K_S.gguf`）・T5 の GGUF・CLIP-L・`ae.safetensors` を `ComfyUI/models/` の下へ
- TripoSG は `<triposg_dir>/code`（リポジトリ）、`<triposg_dir>/weights/TripoSG`（Hugging Face の重み）、`<triposg_dir>/site`（ComfyUI の Python に足りない部品を `pip --target --no-deps` で）
- **`diso` は入れない、RMBG-1.4 は取らない**（非商用のライセンス。理由は THIRD_PARTY.md）
- 任意：Qwen-Image-Edit-2511（絵の一部を言葉で直す）、Hunyuan3D-2mv（複数の向きの絵から形）。**Hunyuan3D-2mv は EU・英国・韓国では使えないライセンス**

## 準備

```powershell
git clone https://github.com/suedaayato-code/image-to-rigged-creature
cd image-to-rigged-creature
Copy-Item config.example.json config.json
notepad config.json      # blender・comfyui_dir・comfyui_python・triposg_dir を自分の場所に
```

| 項目 | 中身 |
|---|---|
| `blender` | `blender.exe` |
| `comfyui_dir` | `ComfyUI_windows_portable` のフォルダ |
| `comfyui_python` | `ComfyUI_windows_portable\python_embeded\python.exe`（CUDA 版 PyTorch 入り） |
| `comfyui_url` | ComfyUI の場所。既定 `http://127.0.0.1:8188` |
| `triposg_dir` | `code/`・`weights/TripoSG/`・`site/` のあるフォルダ |
| `python` | 軽い段（`img_sheet`・`skin_1_prep`）用の Python |
| `work_dir` | 作った物を置く場所（下のコマンドで自分で使うだけ） |

どの段も `run.py` から動かす。`config.json` を見て Blender・ComfyUI の Python・ふつうの Python を選ぶ。

```powershell
python run.py <段> <引数>            # 動かす
python run.py --dry-run <段> <引数>  # 組み立てたコマンドを表示するだけ
```

下のコマンドは次の変数を使う。

```powershell
$W   = "D:\creatures\raptor"          # 生き物ごとに 1 フォルダ
$FIT = "examples\raptor_fit.json"     # 自分の生き物用にコピーして書き換える
```

生き物のフォルダには `images\ mesh\ fit\ skin\ eye\ tex\ anim\` ができる。

## 段の一覧

| 段 | スクリプト | 何をするか | 出力 |
|---|---|---|---|
| 1 | `flux_generate` → `img_sheet` | 同じ言葉で灰色の粘土調の候補を 8 枚描き、番号付きの一覧にする。**どれを使うかは人が選ぶ** | `images\<名前>_s1〜8.png` |
| 1' | `flux_generate`（元の絵から） | 選んだ 1 枚を描き直し（denoise 0.45）、もう一度選ぶ | `images\<名前>_redo_s*.png` |
| 1'' | `qwen_edit`（任意） | 1〜2 か所だけ言葉で直す（「Add two horns …」） | `images\<名前>_s*.png` |
| 2 | `triposg_run` | 無地の背景を自前で切り抜き、形（色なし）を作る | `mesh\<名前>.glb` |
| 2' | `hunyuan_mv`（任意・ライセンスの制限あり） | 正面・横・後ろの絵から形を作る | `mesh\<名前>_mv.glb` |
| 3a | `fit_1_orient` | 頭を +X、足を Z=0、高さ 1.2m にし、関節を読む 5cm 格子の横・上の絵を出す | `fit\<名前>_fit1.*` |
| 3a' | `solid_fill`（中が空洞のときだけ） | 形の中を埋めて、自動の重みが付くようにする | `fit\<名前>_fit1s.blend` |
| 3b | `fit_2_rig` | 皮を 1 枚にし、書いた関節で骨を入れ、尾をまっすぐ、脚を比率に、新しい立ち姿に | `fit\<名前>_fit2.*` |
| 3c | `fit_3_lod` | 三角形を減らす（骨の重みは残る） | `fit\<名前>_fit3.blend` |
| 4a | `flux_generate` → `skin_1_prep` | 写真風の皮の絵を継ぎ目なしにし、平均の色を JSON の色に合わせる | `skin\T_*_Color/Height.png` |
| 4 | `tex_1_bake` | UV を開き、鱗・縞・目・爪・牙を材質で作ってテクスチャに焼く | `tex\T_<Name>_*.png`、`fit\<名前>_tex1.blend` |
| 4b | `fur_1_shells`（任意） | 毛のある動物の毛の殻 | `fit\<名前>_fur1.blend` |
| 5 | `anim_1_keys`（2 本足）／`anim_2_quad`（4 本足・翼） | 足の IK、歩き・走り・待機・攻撃・跳び・死を数式で打ち、FBX に書き出す | `anim\SK_<Name>.fbx`、`_sheet.png` |
| 確認 | `render_views` | どのメッシュでも 4 方向の粘土の絵 | |

各段のコマンドは英語版 README の「The steps」と同じ（`python run.py ...` の形）。例：

```powershell
# 1. 絵（先に ComfyUI を起動しておく）
1..8 | ForEach-Object { python run.py flux_generate "$W\images" raptor $_ 1024 1024 "grayscale clay render of ..." }
python run.py img_sheet "$W\images\candidates.png" (Get-ChildItem "$W\images\raptor_s*.png" | Sort-Object Name).FullName
11..14 | ForEach-Object { python run.py flux_generate "$W\images" raptor_redo $_ 0 0 "grayscale clay render of ..." "$W\images\raptor_s2.png" 0.45 }
# 2. 形（ComfyUI は止める）
python run.py triposg_run "$W\images\raptor_redo_s12.png" "$W\mesh\raptor.glb" 42 50 7.0 9
# 3. 骨（fit_1 の格子の絵から関節を読んで $FIT の Joints に書いてから fit_2）
python run.py fit_1_orient "$W\mesh\raptor.glb" "$W\fit\raptor_fit1.blend" 1.2 Raptor
python run.py fit_2_rig "$W\fit\raptor_fit1.blend" "$W\fit\raptor_fit2.blend" $FIT
python run.py fit_3_lod "$W\fit\raptor_fit2.blend" "$W\fit\raptor_fit3.blend" 25000
# 4. 色
python run.py skin_1_prep $W $FIT
python run.py tex_1_bake "$W\fit\raptor_fit3.blend" "$W\fit\raptor_tex1.blend" $FIT "$W\tex"
# 5. 動き
python run.py anim_1_keys "$W\fit\raptor_tex1.blend" "$W\anim\SK_Raptor" $FIT
```

## 決まりと落とし穴

ラプトル・T-rex・ドラゴン 3 体・宙に浮かぶ長い竜を作って分かったこと。

**始める前に**
- たてがみ・開いた口・ひげ・翼のように薄い所や込み入った所がある生き物は、1 枚からの形だけで決めない。1 枚からだと薄い所は開いた膜（向きがばらばら、裏から見ると穴）になり、あごも崩れやすい。複数の向きからの形（2'）も作り、元の絵に近い方を選ぶ
- **色を塗る前に、形を元の絵と見比べる**。横・正面・斜めの粘土の絵を元の絵と並べ、頭・口・あご・目の位置を合わせてから進む。後で形を直すと、骨・重み・焼き込みを全部やり直すことになる
- 見た目第一。三角形を無理に減らさない。重くなってから減らす。頭・顔・手先には多めに配る
- 確認の絵はゲームと同じ条件で撮る（材質は片面だけ描く。裏も描くと穴が隠れる）。いろいろな向きから、頭は寄って。直したら同じ向きで撮り直す
- おかしい所は、推測で数値をいじらず、まず原因を確かめる（面の属性・重み・向きを絵に出して読む）

**絵と形**
- 元の絵は灰色の粘土調にする。色・模様・照明が無いので、立体化が形を読み違えにくい
- 真横の絵からだと体が平たくなる（幅が長さの 12%）。斜め前だと 43%。ただし、とぐろを巻いた姿は斜めだと板のように平たくなり、横の方が厚みが出た
- 粘土調でも脚が 3 本の絵が出ることがある。fit_1 の上からの絵で脚の数を数えてから進む
- 牙は TripoSG ではほぼ出ない。`Skin.Teeth`（口の線に沿った曲がった円すい）で足す
- 細い毛（たてがみ・尾の房）はギザギザの塊に、ひげは切り抜きで消える。後で足す
- TripoSG や Cycles の焼き込みは、ComfyUI を止めてから（VRAM の取り合いで止まる）

**骨**
- 関節の位置は fit_1 の格子の絵から目で読む。形を作り直したら読み直す
- 大きな種でも fit_1 は 1.2m で流す（格子の数字が読める）。最後の大きさは `Fit.HeightM`
- 斜めの絵からの形は頭が横を向いていることがある（鼻先で 9cm）。`Fit.CenterLine: true` で中心を Y=0 にそろえてから `Fit.Symmetrize: "+Y"` で左を右へ写す。そろえずに写すと鼻先が 2 つになった
- 翼のように横へ張り出す形は、中心を翼の先で測ってしまう。`Fit.CenterLineHalfWidthCm` で幅を絞る。首や尾が横へ流れる形は `Fit.CenterLineTrack`。左右が本当に違うなら `Symmetrize` を null にして `_R` の鎖も書く
- 中が空洞の形（外の壁の内側にもう 1 枚の壁）は、Blender の自動の重みが全部の点で失敗する（fit_2 の `unweighted verts` がほぼ全部）。`solid_fill` で埋める。埋めるとたてがみのすき間や開いた口も閉じるので、`keep` の箱でそこだけ生成したままの三角形を残す
- 残した薄い面（`keep`）は、閉じた本体の外向きにそろえる（fit_2）、減らした後に両面にする（`Skin.KeepTwoSided`）、浮いたかけらを消す（`Fit.Reshape.DropKeep`）、薄い所の色（`Tips`）の計算に入れない
- 論文の脚の骨の長さ（`Paper`：大腿骨・脛骨・中足骨）は比率だけを使う。無くてもよい（脚は形のままの長さ）

**色**
- Blender 5.3 では、焼く前にノードの選択を変えると焼いた絵が真っ黒になる（`tex_1_bake` は active だけを変える）
- 法線マップは OpenGL（+Y）。Unreal では緑を反転する
- 皮の絵は 2048×1024 で描いて左 1024px を切る（正方形だと真ん中に線が入る）。言葉に「the pattern continues evenly across the whole frame with no centre line and no edges, flat top-down view, even soft overcast light」を足す
- 細かい形（首のしわ・鼻の穴・筋肉）は、fit_2 が残す TripoSG のままの形（`<Name>High`）から法線マップに焼く。強さは `Skin.DetailStrength`
- `fur_1_shells` は BaseColor の透明度に書く。`tex_1_bake` を流し直したら毛の段も流し直す

**動き**
- `anim_1_keys` は 2 本足用。4 本足と翼は `anim_2_quad`（骨の名前は `Anim.Quad`、足の順番は `Anim.Walk/Run.Phase`）
- 走り・歩きはその場で動く。`Anim.Walk/Run.SpeedMps` が足の滑らない速さ（ゲームの移動の速さに使う）
- `Anim.SizeScale` はスクリプトの中の小さな固定の距離（1.2m の生き物用）に掛ける

## ライセンス

MIT（[LICENSE](LICENSE)）。呼び出す道具・モデルにはそれぞれのライセンスがある（[THIRD_PARTY.md](THIRD_PARTY.md)）。このリポジトリにはそれらを入れていない。
