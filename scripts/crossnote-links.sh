#!/bin/bash
# 重建/校验 MPE 预览环境（.crossnote）的本机链接层：
#   .crossnote/{parser.js,style.less,config.js,head.html,README.md} -> $CROSSNOTE_SRC/*
#   .crossnote/{scripts,tests,vendor} -> $CROSSNOTE_SRC/*（目录级软链）
#   .crossnote/{pseudocode-runtime.js,theme-toggle.js} == 与事实源同 inode 的硬链
#
# 用法：
#   bash scripts/crossnote-links.sh          重建本仓农场，并体检全局层（幂等，可反复跑）
#   bash scripts/crossnote-links.sh --check  只读校验：本机所有农场、全局层、脚本与技能资产副本
#
# 为什么混合链接：crossnote 加载 config/parser/style/head 走 fs.readFile
# 跟软链、不做边界检查；而经 @import 注入预览的 .js（pseudocode-runtime、
# theme-toggle）要过 isPathInsideProjectDirectory 的 realpathSync 校验——
# 指到 workspace 外的软链会被拒，硬链同 inode 才算"仓内实体文件"。
#
# $CROSSNOTE_SRC 是唯一事实源（默认 agent-maintenance 的预览资源目录，
# agent-maintenance 仓跟踪——改任一仓的软链文件 = 直接改它，各仓即时同步）。
# 已知软肋：编辑器原子保存与 pre-commit 格式化回写（gfs 写临时再 rename）
# 都换 inode → 硬链变陈旧——内容分歧时重跑本脚本重建即可。clone 后或链接
# 损坏同样跑一遍；拿不准先 --check。
set -euo pipefail
cd "$(dirname "$0")/.."

# 与 agent-links.sh 同一约定：按 <repo>/scripts/ 布局定位仓根——直接在事实源
# assets/ 下跑会把链接农场建进模板目录，仓根标志不在即拒。
[[ -f AGENTS.md || -d .git ]] || {
  echo "error: $(pwd) 不是仓根（无 AGENTS.md/.git）——脚本应拷进目标仓 scripts/ 后再跑" >&2
  exit 1
}

SRC="${CROSSNOTE_SRC:-$HOME/src/agent-maintenance/assets/.crossnote}"
[[ -d $SRC ]] || {
  echo "error: crossnote 事实源不存在：$SRC（可用 CROSSNOTE_SRC= 改指）" >&2
  exit 1
}
for f in parser.js style.less config.js head.html README.md pseudocode-runtime.js theme-toggle.js; do
  [[ -f $SRC/$f ]] || {
    echo "error: 事实源缺文件：$SRC/$f" >&2
    exit 1
  }
done
for d in scripts tests vendor; do
  [[ -d $SRC/$d ]] || {
    echo "error: 事实源缺目录：$SRC/$d" >&2
    exit 1
  }
done

MODE=build
case ${1:-} in
--check) MODE=check ;;
"") ;;
*)
  echo "error: 未知参数 $1（不带参数=重建；--check=只读校验）" >&2
  exit 2
  ;;
esac

# 只读校验一个农场：软链必须活且指向事实源，硬链必须与事实源同 inode。
# 实体文件视为有意分叉（per-repo 定制），只 warn 不计错。
check_farm() {
  local dir=$1 bad=0 item p name
  for item in parser.js style.less config.js head.html README.md scripts tests vendor; do
    p=$dir/$item
    if [[ -L $p ]]; then
      if [[ ! -e $p ]]; then
        echo "error: 软链 dangling：$p -> $(readlink "$p")" >&2
        bad=1
      elif [[ $(readlink "$p") != "$SRC/$item" ]]; then
        echo "error: 软链未指向事实源：$p -> $(readlink "$p")" >&2
        bad=1
      fi
    elif [[ -e $p ]]; then
      echo "warn: $p 是实体文件（有意分叉？改事实源不会到达这里）" >&2
    else
      echo "error: 农场缺 $item：$dir" >&2
      bad=1
    fi
  done
  for name in pseudocode-runtime.js theme-toggle.js; do
    p=$dir/$name
    if [[ -L $p ]]; then
      echo "error: 硬链位是软链（realpath 边界检查会拒）：$p" >&2
      bad=1
    elif [[ ! -e $p ]]; then
      echo "error: 农场缺 $name：$dir" >&2
      bad=1
    elif [[ $p -ef $SRC/$name ]]; then
      : # 同 inode，正常
    elif cmp -s "$p" "$SRC/$name"; then
      echo "error: 硬链已断但内容一致（重跑本脚本自愈）：$p" >&2
      bad=1
    else
      echo "error: 硬链已断且内容分歧：$p" >&2
      bad=1
    fi
  done
  [[ $bad != 0 ]] || printf 'farm ok    %s\n' "${dir/#$HOME/~}"
  return $bad
}

# 全局层体检：~/.local/state/crossnote/style.less 应是指向事实源的活软链——
# 全局与仓库 style.less 同源时 extension.js 的 globalCss dedupe 才走单份分支。
# 软链 dangling 时 MPE 读失败会原地回写 ~235B 默认 stub——写穿软链就是直接
# 覆盖事实源，所以这里对非活链报 error；实体文件（含 MPE 写的 stub）只 warn，
# 全局层是机器状态不属仓内容，不动手替换。
check_global() {
  local g="$HOME/.local/state/crossnote/style.less" bad=0
  if [[ -L $g ]]; then
    if [[ $g -ef $SRC/style.less ]]; then
      printf 'global ok  %s\n' "${g/#$HOME/~}"
    else
      echo "error: $g 软链未指向事实源 ($(readlink "$g" || echo '?'))——" >&2
      echo "       若已 dangling，MPE 下次读失败会写穿覆盖事实源；" >&2
      echo "       修复：ln -sfn '$SRC/style.less' '$g'" >&2
      bad=1
    fi
  elif [[ -e $g ]]; then
    echo "warn: $g 是实体文件（可能是 MPE 回写的 stub 或旧定制）——" >&2
    echo "      全局层与事实源分叉，globalCss 走 concat 双份；" >&2
    echo "      要统一就备份后 ln -sfn '$SRC/style.less' '$g'" >&2
  else
    echo "warn: $g 不存在——全局层未启用，MPE 会自写默认 stub；" >&2
    echo "      要启用全局样式：mkdir -p '${g%/*}' && ln -s '$SRC/style.less' '$g'" >&2
  fi
  return $bad
}

# 产物层不许手改：脚本副本与技能资产副本必须与事实源逐字节一致。
# 这两处被静默编辑过就会分叉——改副本不会到达任何农场，也不报错，
# 只能靠比对发现。参考脚本优先取事实源仓里那份（CROSSNOTE_LINKS 可覆盖）。
check_copies() {
  local ref=${CROSSNOTE_LINKS:-} bad=0 n=0 f cand
  if [[ -z $ref && $SRC == */assets/.crossnote ]]; then
    cand="${SRC%/assets/.crossnote}/scripts/crossnote-links.sh"
    [[ -f $cand ]] && ref=$cand
  fi
  if [[ -z $ref ]]; then
    echo "warn: 定位不到事实源脚本（设 CROSSNOTE_LINKS= 指定），跳过副本比对" >&2
    return 0
  fi
  # 消费者 = 有农场的仓；无农场的杂散副本不参与预览，只提示不报错。
  for f in "$HOME"/src/*/scripts/crossnote-links.sh \
    "$HOME"/.agents/scripts/crossnote-links.sh; do
    [[ -f $f ]] || continue
    [[ $f -ef $ref ]] && continue
    if [[ ! -d ${f%/scripts/crossnote-links.sh}/.crossnote ]]; then
      echo "warn: ${f%/scripts/crossnote-links.sh} 没有农场，脚本是闲置副本（可删）" >&2
      continue
    fi
    if cmp -s "$f" "$ref"; then
      n=$((n + 1))
    else
      echo "error: 脚本副本与事实源不一致：$f" >&2
      echo "       同步：cp '$ref' '$f'" >&2
      bad=1
    fi
  done
  # 技能载荷是另一台机器的安装源，必须与事实源逐字节一致。
  for f in "$HOME"/src/*/skills/*/assets/scripts/crossnote-links.sh; do
    [[ -f $f ]] || continue
    if cmp -s "$f" "$ref"; then
      n=$((n + 1))
    else
      echo "error: 技能载荷脚本与事实源不一致：$f" >&2
      echo "       同步：cp '$ref' '$f'" >&2
      bad=1
    fi
  done
  for f in "$HOME"/src/*/skills/*/assets/.crossnote; do
    [[ -d $f ]] || continue
    [[ $f -ef $SRC ]] && continue
    if diff -rq "$SRC" "$f" >/dev/null 2>&1; then
      n=$((n + 1))
    else
      echo "error: 技能资产副本与事实源不一致：$f" >&2
      diff -rq "$SRC" "$f" 2>&1 | sed 's/^/       /' >&2
      echo "       同步：rsync -a --delete '$SRC/' '$f/'" >&2
      bad=1
    fi
  done
  [[ $bad != 0 ]] || printf 'copy ok    %s 份副本与事实源一致\n' "$n"
  return $bad
}

if [[ $MODE == check ]]; then
  rc=0
  [[ -d .crossnote ]] && { check_farm .crossnote || rc=1; }
  for d in "$HOME"/src/*/.crossnote "$HOME"/.agents/.crossnote; do
    [[ -d $d ]] || continue
    [[ $d -ef .crossnote ]] && continue
    check_farm "$d" || rc=1
  done
  check_global || rc=1
  check_copies || rc=1
  [[ $rc == 0 ]] || {
    echo "check: 有问题（见上）——要重建就在对应仓跑不带参数的版本" >&2
    exit 1
  }
  echo "check: 全部一致"
  exit 0
fi

# 硬链要求本仓与事实源同文件系统——跨设备要到 ln 才炸 EXDEV，提前比 device
# id 把话说清楚（GNU stat -c；BSD/macOS stat -f）。
src_dev=$(stat -c %d "$SRC" 2>/dev/null || stat -f %d "$SRC")
repo_dev=$(stat -c %d . 2>/dev/null || stat -f %d .)
[[ $src_dev == "$repo_dev" ]] || {
  echo "error: 事实源与本仓不在同一文件系统（dev $src_dev vs $repo_dev）——" >&2
  echo "       pseudocode-runtime.js/theme-toggle.js 无法硬链；" >&2
  echo "       把 CROSSNOTE_SRC 指到同盘副本再跑" >&2
  exit 1
}

mkdir -p .crossnote

# MPE 0.8.36 自动填充的默认 stub（打包态 extension.js 实证）：`.crossnote/`
# 目录已存在而文件缺失/不可读时原地写这些固定内容——是纯 filler 不是仓内
# 定制，内容与 stub 一致即可安全转软链；stub 随 MPE 改版会变，那时退化为
# 原有的拒绝覆盖（安全侧）。
mpe_stub() {
  case $1 in
  parser.js)
    cat <<'STUB'
({
  // Please visit the URL below for more information:
  // https://shd101wyy.github.io/markdown-preview-enhanced/#/extend-parser

  onWillParseMarkdown: async function(markdown) {
    return markdown;
  },

  onDidParseMarkdown: async function(html) {
    return html;
  },
})
STUB
    ;;
  config.js)
    cat <<'STUB'
({
  katexConfig: {
  "macros": {}
},

  mathjaxConfig: {
  "tex": {},
  "options": {},
  "loader": {}
},

  mermaidConfig: {
  "startOnLoad": false
},
})
STUB
    ;;
  head.html)
    cat <<'STUB'
<!-- The content below will be included at the end of the <head> element. -->
<script type="text/javascript">
  document.addEventListener("DOMContentLoaded", function () {
    // your code here
  });
</script>
STUB
    ;;
  style.less)
    cat <<'STUB'

/* Please visit the URL below for more information: */
/*   https://shd101wyy.github.io/markdown-preview-enhanced/#/customize-css */

.markdown-preview.markdown-preview {
  // modify your style here
  // eg: background-color: blue;
}
STUB
    ;;
  *) return 1 ;;
  esac
}

# 可软链项（配置四件套 + 说明 + 构建/测试工具目录）
for item in parser.js style.less config.js head.html README.md scripts tests vendor; do
  dest=".crossnote/$item"
  if [[ -e $dest && ! -L $dest ]]; then
    # stub 比对忽略全部空白——编辑器顺手 trim 行尾空白不该算"仓内定制"
    if [[ -f $dest ]] && stub=$(mpe_stub "$item") &&
      [[ $(tr -d '[:space:]' <<<"$stub") == "$(tr -d '[:space:]' <"$dest")" ]]; then
      rm "$dest" # MPE 自动 stub（预览先于建农场打开过），转软链
    else
      echo "error: $dest 是实体文件/目录（仓内定制或待迁移副本），拒绝覆盖——" >&2
      echo "       要分叉就保留它；要回同步就删掉重跑本脚本" >&2
      exit 1
    fi
  fi
  ln -sfn "$SRC/$item" "$dest"
done

# 经 @import 注入预览的 .js 只能硬链：同 inode 才过 realpath 边界检查
for name in pseudocode-runtime.js theme-toggle.js; do
  rt=".crossnote/$name"
  if [[ -L $rt ]]; then
    rm "$rt" # 软链必被边界检查拒，直接转硬链
    ln "$SRC/$name" "$rt"
  elif [[ ! -e $rt ]]; then
    ln "$SRC/$name" "$rt"
  elif [[ $rt -ef $SRC/$name ]]; then
    : # 已是同 inode，无操作
  elif cmp -s "$SRC/$name" "$rt"; then
    rm "$rt" # 内容一致的实体副本：转硬链
    ln "$SRC/$name" "$rt"
  else
    echo "error: $rt 是实体文件且与事实源内容分歧，拒绝覆盖——" >&2
    echo "       保留分叉则不管；回同步就删掉重跑本脚本" >&2
    exit 1
  fi
done

echo "linked: .crossnote/* -> $SRC"'（runtime js 为硬链）'

check_global || exit 1
