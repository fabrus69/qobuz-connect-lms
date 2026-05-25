package Plugins::QobuzConnect::Settings;

use strict;
use base qw(Slim::Web::Settings);

use Slim::Utils::Log;
use Slim::Utils::Prefs;

my $log   = logger('plugin.qobuzconnect');
my $prefs = preferences('plugin.qobuzconnect');

sub name {
	return Slim::Web::HTTP::CSRF->protectName('PLUGIN_QOBUZCONNECT');
}

sub page {
	return Slim::Web::HTTP::CSRF->protectURI('plugins/QobuzConnect/settings/basic.html');
}

sub prefs {
	return ($prefs, qw(
		email
		device_name
		player_mac
		max_quality
		http_port
		proxy_port
		log_level
	));
}

sub handler {
	my ($class, $client, $params, $callback, @args) = @_;

	if ($params->{saveSettings}) {
		my $password = $params->{pref_password} // '';
		if ($password) {
			my $email  = $params->{pref_email} // $prefs->get('email') // '';
			my $result = Plugins::QobuzConnect::Plugin->login_qobuz($email, $password);
			if ($result->{ok}) {
				$params->{login_ok}           = 1;
				$params->{login_display_name} = $result->{display_name};
			} else {
				$params->{login_error} = $result->{error};
			}
		}
		Plugins::QobuzConnect::Plugin->restart_bridge();
	}

	my $status = Plugins::QobuzConnect::Plugin->bridge_status();
	$params->{bridge_running} = $status->{running} ? 1 : 0;
	$params->{bridge_pid}     = $status->{pid} || '';

	$params->{qobuz_logged_in}    = $prefs->get('user_id') ? 1 : 0;
	$params->{qobuz_display_name} = $prefs->get('display_name') // '';
	$params->{qobuz_user_id}      = $prefs->get('user_id') // '';

	my @players;
	for my $c (Slim::Player::Client::clients()) {
		push @players, { mac => $c->id(), name => $c->name() };
	}
	$params->{lms_players} = \@players;

	return $class->SUPER::handler($client, $params, $callback, @args);
}

1;
