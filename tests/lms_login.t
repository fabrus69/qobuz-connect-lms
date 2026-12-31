use strict;
use warnings;
use Test::More;
use FindBin;
use Digest::MD5 qw(md5_hex);

# Simulate a successful login without network access or real account data.
package Local::Prefs;
sub set { $_[0]->{$_[1]} = $_[2] }
sub get { $_[0]->{$_[1]} }
sub info {}

package LWP::UserAgent;
sub new { bless {}, shift }
sub post { return shift }
sub is_success { 1 }
sub content { '{}' }

package main;
my $prefs = bless { password => 'old' }, 'Local::Prefs';
my $log = $prefs;
sub decode_json { return { user => { id => 42 }, user_auth_token => 'test-only' } }
open my $fh, '<', "$FindBin::Bin/../Plugins/QobuzConnect/Plugin.pm" or die $!;
my $source = do { local $/; <$fh> };
my ($handler) = $source =~ /^(sub login_qobuz \{.*?^\})/ms;
die "Missing Perl handler" unless $handler;
eval $handler;
die $@ if $@;
my $result = login_qobuz('Plugin', 'user@example.invalid', 'temporary');
ok($result->{ok}, 'authenticated');
is($prefs->{password}, '', 'password discarded after login');
is($prefs->{auth_token}, 'test-only', 'session retained');
done_testing();
