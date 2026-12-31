use strict;
use warnings;
use Test::More;
use FindBin;

# Exercise the plugin dispatch handler without starting a real LMS server.
package Slim::Player::Playlist;
sub count { 1 }
sub url { $_[0]->{url} }

package Local::Request;
sub client { $_[0] }
sub getParam { $_[0]->{$_[1]} }
sub isStopped { $_[0]->{stopped} }
sub execute {
    my ($self, $command) = @_;
    push @{$self->{commands}}, $command;
    return $self;
}
sub isStatusDone { $_[0]->{accepted} }
sub addResult { $_[0]->{$_[1]} = $_[2] }
sub setStatusDone { $_[0]->{done} = 1 }
sub setStatusBadParams { $_[0]->{bad} = 1 }

package main;
open my $fh, '<', "$FindBin::Bin/../Plugins/QobuzConnect/Plugin.pm" or die $!;
my $source = do { local $/; <$fh> };
my ($handler) = $source =~ /^(sub _cmd_start_at \{.*?^\})/ms;
die "Missing Perl handler" unless $handler;
eval $handler;
die $@ if $@;

sub send_request {
    my $request = bless {
        _position_ms => 52569, _url => 'stream', url => 'stream',
        stopped => 1, accepted => 1, commands => [], @_
    }, 'Local::Request';
    _cmd_start_at($request);
    return $request;
}

my $ok = send_request();
is_deeply($ok->{commands}, [['playlist','jump',0,0,0,{timeOffset=>52.569}]],
    'one jump with a fractional second offset');
is($ok->{_outcome}, 'started', 'native start confirmed');
is(send_request(accepted=>0)->{_outcome}, 'unsupported', 'explicit rejection');
is_deeply(send_request(url=>'radio')->{commands}, [], 'playlist replaced');
is_deeply(send_request(stopped=>0)->{commands}, [], 'already playing');
ok(send_request(_position_ms=>-1)->{bad}, 'invalid position');
done_testing();
