use strict;
use warnings;
use Test::More;
use FindBin;
use IPC::Open2 qw(open2);
use JSON::PP qw(decode_json);
use File::Temp qw(tempfile);
use Time::HiRes ();

package Local::Prefs;
sub set { $_[0]->{$_[1]} = $_[2] }
sub get { $_[0]->{$_[1]} }

package main;
my $prefs = bless { password => 'old' }, 'Local::Prefs';
my $log = $prefs;
open my $fh, '<', "$FindBin::Bin/../Plugins/QobuzConnect/Plugin.pm" or die $!;
my $source = do { local $/; <$fh> };
my ($handler) = $source =~ /^(my %pending;.*?)(?=^sub bridge_status)/ms;
die "Missing OAuth handler" unless $handler;
eval $handler;
die $@ if $@;
my $nonce = oauth_nonce();
like($nonce, qr/^[a-f0-9]{48}$/, 'random state');
isnt(oauth_nonce(), $nonce, 'separate states');
ok(!start_oauth('Plugin', 'invalid', 'bad'), 'unknown state rejected');
is(oauth_status(), 'idle', 'no worker launched');
start_oauth('Plugin', $nonce, '');
is(oauth_status(), 'error', 'empty callback refused');
ok(!start_oauth('Plugin', $nonce, 'replay'), 'state consumed');
ok(!_save_oauth({user_id => 42}), 'incomplete data rejected');
ok(_save_oauth({user_id => 42, user_auth_token => 'test-only'}), 'valid result');
is($prefs->{password}, '', 'password discarded');
is($prefs->{auth_token}, 'test-only', 'session retained');
ok(!_save_oauth({user_id => 42, user_auth_token => "x\ny"}), 'invalid token');
is($prefs->{auth_token}, 'test-only', 'failed login preserves session');
# Exercise the non-blocking pipe and restart with a stand-in for the OAuth worker.
my ($worker_file, $worker_path) = tempfile(UNLINK => 1);
print {$worker_file} <<'WORKER';
if (@ARGV == 1 && $ARGV[0] eq '--prepare') {
    die "unexpected input" if defined <STDIN>;
    print '{"ready":true}';
    exit 0;
}
die "unexpected arguments" unless @ARGV == 1 && $ARGV[0] eq '--lms-oauth';
die "wrong code" unless <STDIN> eq "test-code\n";
print '{"user_id":"123","user_auth_token":"new-session","display_name":"Test"}';
WORKER
close $worker_file;
my $restarts = 0;
sub _python3 { $^X }
sub _bridge_script { $worker_path }
sub Slim::Utils::Timers::setTimer {}
sub Local::Prefs::warn {}
sub Local::Prefs::info {}
sub Local::Prefs::restart_bridge { ++$restarts }
_start_worker($prefs, '--prepare');
is(oauth_status(), 'pending', 'prepare blocks OAuth during installation');
for (1..200) {
    last unless oauth_status() eq 'pending';
    Time::HiRes::sleep(0.01);
    _poll_oauth($prefs);
}
is(oauth_status(), 'idle', 'ready for OAuth after setup');
is($restarts, 0, 'setup does not start playback');
is($prefs->{auth_token}, 'test-only', 'setup preserves any session');
start_oauth($prefs, oauth_nonce(), 'test-code');
is(oauth_status(), 'pending', 'exchange in progress');
for (1..200) {
    last unless oauth_status() eq 'pending';
    Time::HiRes::sleep(0.01);
    _poll_oauth($prefs);
}
is(oauth_status(), 'idle', 'exchange completed');
is($prefs->{auth_token}, 'new-session', 'received session over pipe');
is($restarts, 1, 'bridge restarted once');
done_testing();
