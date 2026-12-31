package Plugins::QobuzConnect::Plugin;

# Qobuz Connect plugin for Logitech Media Server (Lyrion Music Server).
#
# This plugin manages the lifecycle of the Python bridge process that:
#   1. Registers a virtual Qobuz Connect device (mDNS + HTTP)
#   2. Receives playback commands from the Qobuz app via WebSocket
#   3. Streams audio to a Squeezebox player via the LMS CLI

use strict;
use warnings;

use base qw(Slim::Plugin::Base);

use File::Basename qw(dirname);
use File::Spec;
use POSIX ();
use Scalar::Util qw(blessed);
use Digest::MD5 qw(md5_hex);
use LWP::UserAgent;
use JSON::XS;
use URI::Escape qw(uri_unescape);

use Slim::Utils::Log;
use Slim::Utils::Prefs;
use Slim::Utils::Timers;

# ---------------------------------------------------------------------------
# Read env.conf written by install.sh so the Perl process inherits the
# bridge directory path without needing LMS to be started with extra env vars.
# ---------------------------------------------------------------------------
{
    my $env_conf = File::Spec->catfile(dirname(__FILE__), 'env.conf');
    if (-f $env_conf) {
        open(my $fh, '<', $env_conf) or warn "Cannot read $env_conf: $!";
        while (my $line = <$fh>) {
            chomp $line;
            next if $line =~ /^\s*#/ || $line !~ /\S/;
            if ($line =~ /^(\w+)=(.+)$/) {
                $ENV{$1} = $2;  # env.conf always takes precedence
            }
        }
        close $fh;
    }
}

my $log = Slim::Utils::Log->addLogCategory({
    category     => 'plugin.qobuzconnect',
    defaultLevel => 'INFO',
    description  => 'Qobuz Connect Plugin',
});

my $prefs = preferences('plugin.qobuzconnect');

# Bridge process handle
my $bridge_pid;
my $bridge_running = 0;

# Watchdog timer interval (seconds)
use constant WATCHDOG_INTERVAL => 30;

# ---------------------------------------------------------------------------
# Plugin lifecycle
# ---------------------------------------------------------------------------

sub initPlugin {
    my $class = shift;

    $class->SUPER::initPlugin(@_);

    # Default preference values
    $prefs->init({
        email        => '',
        password     => '',
        user_id      => '',
        auth_token   => '',
        display_name => '',
        device_name  => 'Squeezebox',
        player_mac   => '',
        max_quality  => 6,
        http_port    => 8690,
        proxy_port   => 7121,
        log_level    => 'info',
    });

    if (main::WEBUI) {
        require Plugins::QobuzConnect::Settings;
        Plugins::QobuzConnect::Settings->new($class);
    }

    Slim::Control::Request::addDispatch(
        ['qobuzconnect', 'nowplaying', '_title', '_artist', '_album', '_artwork'],
        [1, 0, 0, \&_cmd_now_playing],
    );

    Slim::Control::Request::addDispatch(
        ['qobuzconnect', 'startat', '_position_ms', '_url'],
        [1, 0, 0, \&_cmd_start_at],
    );

    # If credentials are stored but token is missing, attempt login before starting bridge
    if ($prefs->get('email') && $prefs->get('password') && !$prefs->get('auth_token')) {
        $class->login_qobuz();
    }

    # Clear the legacy password once this installation has a usable token.
    if ($prefs->get('auth_token') && $prefs->get('password')) {
        $prefs->set('password', '');
    }

    # Start the bridge after a short delay so LMS finishes its own init first
    Slim::Utils::Timers::setTimer($class, Time::HiRes::time() + 5, \&_start_bridge);

    $log->info('Qobuz Connect plugin initialized');
}

sub shutdownPlugin {
    my $class = shift;
    Slim::Utils::Timers::killTimers($class, \&_watchdog);
    _stop_bridge();
    $log->info('Qobuz Connect plugin shut down');
}

sub getDisplayName { 'PLUGIN_QOBUZCONNECT' }

# ---------------------------------------------------------------------------
# Bridge process management
# ---------------------------------------------------------------------------

sub _bridge_script {
    # The bridge lives alongside this plugin file, two directories up under
    # lms-plugin/bridge/__main__.py.  When installed via install.sh the full
    # path is written into the QOBUZCONNECT_BRIDGE_DIR env var; fall back to
    # a relative path from the plugin source otherwise.
    my $env_dir = $ENV{QOBUZCONNECT_BRIDGE_DIR};
    return File::Spec->catfile($env_dir, '__main__.py') if $env_dir && -f File::Spec->catfile($env_dir, '__main__.py');

    # Relative: Plugins/QobuzConnect/ → ../../bridge/__main__.py
    my $plugin_dir = File::Spec->rel2abs(
        File::Spec->catdir(__FILE__, '..', '..', '..', '..', 'bridge')
    );
    return File::Spec->catfile($plugin_dir, '__main__.py');
}

sub _python3 {
    return $ENV{QOBUZCONNECT_PYTHON} || 'python3';
}

sub _build_env {
    my %env = %ENV;
    # Older plugin versions do not register the native start command.
    $env{QOBUZCONNECT_START_AT} = 1;

    $env{QOBUZ_USER_ID}            = $prefs->get('user_id')      // '';
    $env{QOBUZ_AUTH_TOKEN}         = $prefs->get('auth_token')   // '';
    $env{QOBUZ_MAX_QUALITY}        = $prefs->get('max_quality')  // 6;
    $env{QOBUZPROXY_DEVICE_NAME}   = $prefs->get('device_name')  // 'Squeezebox';
    $env{LMS_HOST}                 = 'localhost';
    $env{LMS_CLI_PORT}             = Slim::Utils::Prefs::preferences('server')->get('cliport') || 9090;
    $env{LMS_PLAYER_MAC}           = $prefs->get('player_mac')   // '';
    $env{QOBUZPROXY_HTTP_PORT}     = $prefs->get('http_port')    // 8690;
    $env{QOBUZPROXY_PROXY_PORT}    = $prefs->get('proxy_port')   // 7121;
    $env{QOBUZPROXY_LOG_LEVEL}     = $prefs->get('log_level')    // 'info';

    return %env;
}

sub _start_bridge {
    my $class = shift;

    my $player_mac = $prefs->get('player_mac') // '';
    unless ($player_mac) {
        $log->warn('No Squeezebox player MAC configured — bridge not started');
        return;
    }

    my $user_id    = $prefs->get('user_id')    // '';
    my $auth_token = $prefs->get('auth_token') // '';
    unless ($user_id && $auth_token) {
        $log->warn('No Qobuz credentials configured — bridge not started');
        return;
    }

    my $script = _bridge_script();
    unless (-f $script) {
        $log->error("Bridge script not found: $script");
        return;
    }

    my $python = _python3();
    my %env    = _build_env();

    $log->info("Starting LMS bridge: $python $script");

    my $pid = fork();
    if (!defined $pid) {
        $log->error("fork() failed: $!");
        return;
    }

    if ($pid == 0) {
        # Child process — use POSIX::dup2 to redirect stdout/stderr
        # without touching Perl's tied STDOUT (Slim::Utils::Log::Trapper).
        %ENV = %env;

        my $log_dir  = Slim::Utils::Prefs::preferences('server')->get('logdir') || '/tmp';
        my $log_file = File::Spec->catfile($log_dir, 'qobuzconnect-bridge.log');
        my $fh;
        if (open($fh, '>>', $log_file) || open($fh, '>>', '/dev/null')) {
            POSIX::dup2(fileno($fh), 1);
            POSIX::dup2(fileno($fh), 2);
            close($fh);
        }

        exec($python, $script);
        POSIX::_exit(1);
    }

    # Parent
    $bridge_pid     = $pid;
    $bridge_running = 1;
    $log->info("Bridge started (PID $bridge_pid)");

    # Schedule watchdog to restart the bridge if it dies
    Slim::Utils::Timers::setTimer($class, Time::HiRes::time() + WATCHDOG_INTERVAL, \&_watchdog);
}

sub _stop_bridge {
    if ($bridge_pid) {
        $log->info("Stopping bridge (PID $bridge_pid)");
        kill('TERM', $bridge_pid);
        waitpid($bridge_pid, 0);
        $bridge_pid     = undef;
        $bridge_running = 0;
    }
}

sub _watchdog {
    my $class = shift;

    if ($bridge_pid) {
        my $result = waitpid($bridge_pid, 1);  # WNOHANG
        if ($result == $bridge_pid || $result == -1) {
            $log->warn("Bridge process died — restarting...");
            $bridge_pid     = undef;
            $bridge_running = 0;
            _start_bridge($class);
            return;  # _start_bridge re-arms the watchdog
        }
    }

    # Re-arm watchdog
    Slim::Utils::Timers::setTimer($class, Time::HiRes::time() + WATCHDOG_INTERVAL, \&_watchdog);
}

# ---------------------------------------------------------------------------
# Public helpers used by Settings.pm
# ---------------------------------------------------------------------------

# The bridge has loaded a single stream without playing it. Recheck ownership
# in the same event-loop turn as the jump, before issuing any playback command.
sub _cmd_start_at {
    my $request = shift;
    my $client = $request->client() or return $request->setStatusBadDispatch();
    my $ms = $request->getParam('_position_ms') // '';
    my $url = $request->getParam('_url') // '';
    return $request->setStatusBadParams() unless $ms =~ /^\d{1,10}$/ && $ms > 0 && length $url;

    my $result = 'changed';
    if ($client->isStopped() && Slim::Player::Playlist::count($client) == 1
        && (Slim::Player::Playlist::url($client, 0) // '') eq $url) {
        # Song::open derives the HTTP byte offset from the time offset.
        my $jump = $client->execute([
            'playlist', 'jump', 0, 0, 0, { timeOffset => $ms / 1000 }
        ]);
        $result = $jump && $jump->isStatusDone() ? 'started' : 'unsupported';
    }
    $request->addResult('_outcome', $result);
    $request->setStatusDone();
}

sub _cmd_now_playing {
    my $request = shift;
    my $client  = $request->client() or return $request->setStatusBadDispatch();

    my $title   = uri_unescape($request->getParam('_title')   // '');
    my $artist  = uri_unescape($request->getParam('_artist')  // '');
    my $album   = uri_unescape($request->getParam('_album')   // '');
    my $artwork = uri_unescape($request->getParam('_artwork') // '');

    my $url = Slim::Player::Playlist::url($client) // '';

    $log->info("Now playing: $artist - $title [$album]");

    # Set the stream title shown in LMS displays
    Slim::Music::Info::setCurrentTitle($url, $title, $client) if $url;

    # Cache the artwork URL so LMS artwork proxy can find it
    if ($artwork && $url) {
        Slim::Utils::Cache->new->set("remote_image_$url", $artwork, '1 day');
    }

    # Store full metadata in the playing song object for web UI queries
    if (my $song = $client->playingSong()) {
        $song->pluginData('meta', {
            title   => $title,
            artist  => $artist,
            album   => $album,
            cover   => $artwork,
        });
    }

    # Update Slim::Schema so artist/album appear in standard status API responses
    if ($url && ($artist || $album)) {
        my %attrs = (TITLE => $title);
        $attrs{ARTIST} = $artist if $artist;
        $attrs{ALBUM}  = $album  if $album;
        eval {
            Slim::Schema->updateOrCreate({
                url        => $url,
                attributes => \%attrs,
                readTags   => 0,
                checkMTime => 0,
            });
        };
        $log->warn("Track metadata update failed: $@") if $@;
    }

    # Notify all connected displays and controllers
    Slim::Control::Request::notifyFromArray($client, ['newmetadata']);

    $request->setStatusDone();
}

sub login_qobuz {
    my ($class, $email, $password) = @_;

    $email    //= $prefs->get('email')    // '';
    $password //= $prefs->get('password') // '';

    unless ($email && $password) {
        return { error => 'Missing email or password' };
    }

    my $ua = LWP::UserAgent->new(timeout => 15, agent => 'Mozilla/5.0');
    my $resp = $ua->post(
        'https://www.qobuz.com/api.json/0.2/user/login',
        'X-App-Id' => '304027809',
        Content_Type => 'application/x-www-form-urlencoded',
        Content => [
            email    => $email,
            password => md5_hex($password),
            app_id   => '304027809',
        ],
    );

    unless ($resp->is_success) {
        my $msg = eval { decode_json($resp->content)->{message} } || $resp->status_line;
        $log->warn("Qobuz login failed: $msg");
        return { error => $msg };
    }

    my $data = eval { decode_json($resp->content) };
    if ($@ || !$data) {
        return { error => 'Invalid response from Qobuz' };
    }

    my $user_id    = $data->{user}{id}       // '';
    my $auth_token = $data->{user_auth_token} // '';
    my $name       = $data->{user}{display_name} // $email;

    unless ($user_id && $auth_token) {
        my $msg = $data->{message} || 'Login failed';
        $log->warn("Qobuz login error: $msg");
        return { error => $msg };
    }

    $prefs->set('email',        $email);
    $prefs->set('password',     '');  # Persist the token only.
    $prefs->set('user_id',      $user_id);
    $prefs->set('auth_token',   $auth_token);
    $prefs->set('display_name', $name);

    $log->info("Logged in to Qobuz as $name (ID: $user_id)");
    return { ok => 1, display_name => $name, user_id => $user_id };
}

sub bridge_status {
    return {
        running => $bridge_running,
        pid     => $bridge_pid,
    };
}

sub restart_bridge {
    my $class = shift;
    Slim::Utils::Timers::killTimers($class, \&_watchdog);
    _stop_bridge();
    _start_bridge($class);
}

1;
