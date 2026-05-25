package Plugins::QobuzConnect::ProtocolHandler;

use strict;
use base 'Slim::Player::Protocols::HTTP';

use Slim::Utils::Log;

my $log = logger('plugin.qobuzconnect');

sub canDirectStream { return 0 }

sub isRemote { 1 }

sub getFormatForURL {
    my ($class, $url) = @_;
    return 'mp3' if $url =~ /\.mp3$/i;
    return 'flc';
}

sub getMetadataFor {
    my ($class, $client, $url) = @_;

    my $song = $client ? $client->playingSong() : undef;
    my $meta = ($song && $song->pluginData('meta')) ? $song->pluginData('meta') : {};

    if (!$meta->{title} && $client) {
        $meta = Plugins::QobuzConnect::Plugin::current_meta($client) // {};
    }

    return {
        title  => $meta->{title}  // '',
        artist => $meta->{artist} // '',
        album  => $meta->{album}  // '',
        cover  => $meta->{cover}  // '',
    };
}

1;
