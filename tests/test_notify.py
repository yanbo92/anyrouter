import os
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from dotenv import load_dotenv

# 添加项目根目录到 PATH
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

load_dotenv(project_root / '.env')

from notify import NotificationKit


@pytest.fixture
def notification_kit(monkeypatch):
	monkeypatch.setenv('EMAIL_USER', 'sender@example.com')
	monkeypatch.setenv('EMAIL_PASS', 'test_password')
	monkeypatch.setenv('EMAIL_TO', 'recipient@example.com')
	monkeypatch.setenv('PUSHPLUS_TOKEN', 'test_token')
	monkeypatch.setenv('DINGDING_WEBHOOK', 'https://oapi.dingtalk.com/robot/send?access_token=test_token')
	monkeypatch.setenv('FEISHU_WEBHOOK', 'https://open.feishu.cn/open-apis/bot/v2/hook/test_token')
	monkeypatch.setenv('WEIXIN_WEBHOOK', 'https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=test_key')
	return NotificationKit()


def test_real_notification():
	"""真实接口测试，需要配置.env.local文件"""
	if os.getenv('ENABLE_REAL_TEST') != 'true':
		pytest.skip('未启用真实接口测试')

	notification_kit = NotificationKit()
	notification_kit.push_message(
		'测试消息', f'这是一条测试消息\n发送时间: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}'
	)


@patch('smtplib.SMTP_SSL')
def test_send_email(mock_smtp, notification_kit, monkeypatch):
	monkeypatch.setenv('EMAIL_USE_SSL', 'true')
	mock_server = MagicMock()
	mock_smtp.return_value = mock_server

	notification_kit.send_email('测试标题', '测试内容')

	assert mock_server.login.called
	assert mock_server.sendmail.called


@patch('notify.httpx.Client')
def test_send_bark(mock_client, monkeypatch):
	monkeypatch.setenv('BARK_URL', 'https://api.day.app/test_key/')
	client = mock_client.return_value.__enter__.return_value
	response = client.post.return_value
	notification_kit = NotificationKit()

	notification_kit.send_bark('测试标题', '测试内容')

	client.post.assert_called_once_with(
		'https://api.day.app/test_key',
		json={'title': '测试标题', 'body': '测试内容', 'group': 'AnyRouter'},
	)
	response.raise_for_status.assert_called_once_with()


@patch('notify.httpx.Client')
def test_send_pushplus(mock_client, notification_kit):
	client = mock_client.return_value.__enter__.return_value
	notification_kit.send_pushplus('测试标题', '测试内容')

	client.post.assert_called_once()
	args = client.post.call_args[1]
	assert 'test_token' in str(args)


@patch('notify.httpx.Client')
def test_send_dingtalk(mock_client, notification_kit):
	client = mock_client.return_value.__enter__.return_value
	notification_kit.send_dingtalk('测试标题', '测试内容')

	expected_webhook = 'https://oapi.dingtalk.com/robot/send?access_token=test_token'
	expected_data = {'msgtype': 'text', 'text': {'content': '测试标题\n测试内容'}}

	client.post.assert_called_once_with(expected_webhook, json=expected_data)


@patch('notify.httpx.Client')
def test_send_feishu(mock_client, notification_kit):
	client = mock_client.return_value.__enter__.return_value
	notification_kit.send_feishu('测试标题', '测试内容')

	client.post.assert_called_once()
	args = client.post.call_args[1]
	assert 'card' in args['json']


@patch('notify.httpx.Client')
def test_send_wecom(mock_client, notification_kit):
	client = mock_client.return_value.__enter__.return_value
	notification_kit.send_wecom('测试标题', '测试内容')

	client.post.assert_called_once_with(
		'https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=test_key',
		json={'msgtype': 'text', 'text': {'content': '测试标题\n测试内容'}},
	)


def test_missing_config(monkeypatch):
	for name in ['EMAIL_USER', 'EMAIL_PASS', 'EMAIL_TO', 'BARK_URL', 'PUSHPLUS_TOKEN']:
		monkeypatch.delenv(name, raising=False)
	kit = NotificationKit()

	with pytest.raises(ValueError, match='Email configuration not set'):
		kit.send_email('测试', '测试')

	with pytest.raises(ValueError, match='Bark URL not configured'):
		kit.send_bark('测试', '测试')

	with pytest.raises(ValueError, match='PushPlus Token not configured'):
		kit.send_pushplus('测试', '测试')


@patch('notify.NotificationKit.send_email')
@patch('notify.NotificationKit.send_bark')
def test_push_message_uses_bark_not_email(mock_bark, mock_email, monkeypatch):
	monkeypatch.setenv('BARK_URL', 'https://api.day.app/test_key')
	notification_kit = NotificationKit()

	notification_kit.push_message('测试标题', '测试内容')

	mock_bark.assert_called_once_with('测试标题', '测试内容')
	mock_email.assert_not_called()
