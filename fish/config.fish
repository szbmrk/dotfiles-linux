# ===========================
# Environment variables
# ===========================
set -gx ANDROID_HOME $HOME/Android/Sdk
set -gx ANDROID_SDK_ROOT $HOME/Android/Sdk
set -gx ANI_CLI_PLAYER vlc
set -gx CAPACITOR_ANDROID_STUDIO_PATH /opt/android-studio/bin/studio.sh
set -gx fish_greeting ""
set -gx JAVA_HOME /usr/lib/jvm/java-21-temurin-jdk
# set -gx LIBGL_ALWAYS_SOFTWARE 1
set -gx MANGOHUD 1
set -gx PI_CODING_AGENT_DIR $HOME/.config/pi
set -gx PNPM_HOME ~/.local/share/pnpm
# set -gx PORTLESS_STATE_DIR /home/szobo/.portless
set -gx PROJECTS_DIR $HOME/Projects
set -gx STARSHIP_CACHE /tmp
set -gx STARSHIP_CONFIG $HOME/.config/starship/starship.toml
set -gx XDG_CONFIG_HOME $HOME/.config
set -gx GHCUP_INSTALL_BASE_PREFIX $HOME

fish_add_path --path --append \
    $HOME/.cargo/bin \
    $HOME/.dotnet/tools \
    $HOME/.elan/bin \
    $HOME/.fly/bin \
    $HOME/.local/bin \
    $HOME/Android/Sdk/platform-tools \
    $HOME/go/bin \
    $HOME/kotlin/kotlinc/bin \
    $HOME/kotlin-lsp/bin \
    $HOME/.cabal/bin \
    /usr/lib/jvm/java-21-temurin-jdk/bin \
    /usr/local/go/bin \
    $PNPM_HOME
fish_add_path --path $HOME/bin

alias c="clear"
alias claer="clear"
alias vim="nvim"
alias cat="bat"
alias lg="lazygit"
alias cc="claude"

# ===========================
# Functions
# ===========================
function home
    clear
    cd $HOME
    fastfetch
end

function config
    cd $HOME/.config
end

function edit_config
    cd $HOME/.config
    nvim .
end

function downloads
    cd $HOME/Downloads
end

function projects
    cd $PROJECTS_DIR
end

function dotfiles_push
    cd $HOME/.config
    git add .
    git commit -m "."
    git push
end

function gitp
    git add .
    git commit -m "."
    git push
end
 
# ===========================
# Make template projects
# ===========================
function _make_template_proj --argument-names template label projname
    if test -z "$projname"
        read -P "Project name: " projname
    end
    if test -z "$projname"
        echo "No project name given!"
        return 1
    end

    if string match -qr '(^\.{1,2}$|/)' -- "$projname"
        echo "Error: use a project name, not a path."
        return 1
    end

    set -l target "$HOME/Projects/$projname"
    if test -e "$target"; or test -L "$target"
        echo "Error: $target already exists."
        return 1
    end

    mkdir -p "$HOME/Projects"; or return 1
    cp -r "$HOME/templates/$template" "$target"; or return 1

    switch "$template"
        case c cpp
            mkdir "$target/include/$projname"; or return 1
    end
    echo "Created new $label project at $target"

    switch "$template"
        case c cpp rust
            set -l makefile_path "$target/Makefile"
            if test -f "$makefile_path"
                sed -i "1iPROJECT_NAME = $projname" "$makefile_path"; or return 1
                echo "Updated Makefile with project name."
            else
                echo "Warning: Makefile not found at '$makefile_path'. Skipping modification."
            end
    end

    if test "$template" = rust
        set -l cargotoml_path "$target/Cargo.toml"
        if test -f "$cargotoml_path"
            sed -i "2iname = \"$projname\"" "$cargotoml_path"; or return 1
            echo "Updated Cargo.toml with project name."
        else
            echo "Warning: Cargo.toml not found at '$cargotoml_path'. Skipping modification."
        end
    end

    cd "$target"; or return 1
    if test "$template" = python
        uv venv .venv; or return 1
        source ".venv/bin/activate.fish"; or return 1
    end
    return 0
end

function make_c_proj
    _make_template_proj c C $argv
end

function make_cpp_proj
    _make_template_proj cpp C++ $argv
end

function make_python_proj
    _make_template_proj python python $argv
end

function make_rust_proj
    _make_template_proj rust rust $argv
end

function make_latex_proj
    _make_template_proj latex LaTeX $argv
end

function make_beamer_proj
    _make_template_proj beamer Beamer $argv
end

function herdr-clean
    for session in (herdr session list | awk '$1 ~ /^main/ {print $1}')
        herdr session stop $session
        herdr session delete $session
    end
end

function tn
    set name (basename "$PWD")
    if set -q TMUX
        tmux new-session -d -s "$name" -c "$PWD" 2>/dev/null
        tmux switch-client -t "$name"
    else
        tmux new-session -A -s "$name" -c "$PWD"
    end
end

eval "$(zoxide init fish --cmd cd)"
starship init fish | source

# opencode
fish_add_path /home/szobo/.opencode/bin

fnm env --use-on-cd --shell fish | source

direnv hook fish | source

# Herdr autorename
for _f in $HOME/.config/herdr/plugins/github/herdr-automatic-rename-*/shell/hook.fish
    test -r "$_f"; and source "$_f"; and break
end

# if status is-interactive
#     and test "$HERDR_ENV" != "1"
#     and test "$TERM_PROGRAM" != "vscode"
#
#     set -l n 1
#
#     while herdr session list --json | grep -q "\"main$n\""
#         set n (math $n + 1)
#     end
#
#     set -l session "main$n"
#
#     herdr session attach "$session"
# 	herdr session stop "$session" >/dev/null 2>&1
# 	herdr session delete "$session" >/dev/null 2>&1
#
#     exit
# end

if status is-interactive
    and not set -q TMUX
    and test "$TERM_PROGRAM" != "vscode"

    set base main
    set session $base
    set i 2

    while tmux has-session -t "$session" 2>/dev/null
        set session "$base$i"
        set i (math $i + 1)
    end

    exec tmux new-session -s "$session" \; set-option -t "$session" destroy-unattached on
end


# BEGIN opam configuration
# This is useful if you're using opam as it adds:
#   - the correct directories to the PATH
#   - auto-completion for the opam binary
# This section can be safely removed at any time if needed.
test -r '/home/szobo/.opam/opam-init/init.fish' && source '/home/szobo/.opam/opam-init/init.fish' > /dev/null 2> /dev/null; or true
# END opam configuration

fish_add_path --prepend --move $HOME/.ghcup/bin
