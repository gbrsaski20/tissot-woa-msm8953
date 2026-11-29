using System;
using System.CodeDom.Compiler;
using System.ComponentModel;
using System.Configuration;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Management;
using System.Media;
using System.Reflection;
using System.Resources;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Runtime.Versioning;
using System.Security.Principal;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: CompilationRelaxations(8)]
[assembly: RuntimeCompatibility(WrapNonExceptionThrows = true)]
[assembly: Debuggable(DebuggableAttribute.DebuggingModes.IgnoreSymbolStoreSequencePoints)]
[assembly: AssemblyTitle("USB Mode Control")]
[assembly: AssemblyDescription("A tool that lets you easily switch USB mode between HOST and DEVICE (enable or disable USB host mode) on your WOA device.")]
[assembly: AssemblyConfiguration("")]
[assembly: AssemblyCompany("WOA Tools Official")]
[assembly: AssemblyProduct("USB Mode Control V9.4")]
[assembly: AssemblyCopyright("© 2023-2026, WOA Tools Official. All rights reserved.")]
[assembly: AssemblyTrademark("")]
[assembly: AssemblyMetadata("IconAttribution", "All in-app icons by Icons8 (https://icons8.com)")]
[assembly: AssemblyMetadata("Authors", "@misha_803")]
[assembly: ComVisible(false)]
[assembly: Guid("8a3665b5-f206-4c44-b40f-d582ddbeb270")]
[assembly: AssemblyFileVersion("9.4.0.0")]
[assembly: TargetFramework(".NETFramework,Version=v4.8", FrameworkDisplayName = ".NET Framework 4.8")]
[assembly: AssemblyVersion("9.4.0.0")]
public class MainForm : Form
{
	private const int HOST_ROLE_VALUE = 1;

	private const int FUNCTION_ROLE_VALUE = 2;

	private const string ROLE_VALUE_NAME = "RoleSwitchMode";

	private const string MSG_TITLE = "USB Mode Control V9.4";

	private static string iconResourceEnabled = "USB_Mode_Control_NEW.Resources.host_enabled.ico";

	private static string iconResourceDisabled = "USB_Mode_Control_NEW.Resources.host_disabled.ico";

	private string pDeviceID;

	private RegistryKey hKey;

	private int newRoleValue;

	private Label statusLabel;

	private Button yesButton;

	private Button noButton;

	private PictureBox iconBox;

	private LoadingSpinner spinner;

	private float? _dpiScale;

	private readonly bool ENABLE_LOGGING;

	private int S(int value)
	{
		if (!_dpiScale.HasValue)
		{
			using Graphics graphics = Graphics.FromHwnd(IntPtr.Zero);
			_dpiScale = graphics.DpiX / 96f;
		}
		return (int)((float)value * _dpiScale.Value);
	}

	public MainForm()
	{
		SuspendLayout();
		Text = "USB Mode Control V9.4";
		base.Size = new Size(S(430), S(180));
		base.StartPosition = FormStartPosition.CenterScreen;
		base.TopMost = true;
		base.FormBorderStyle = FormBorderStyle.FixedDialog;
		base.MaximizeBox = false;
		iconBox = new PictureBox
		{
			Size = new Size(S(48), S(48)),
			Location = new Point(S(20), S(25)),
			SizeMode = PictureBoxSizeMode.StretchImage,
			Visible = false
		};
		base.Controls.Add(iconBox);
		statusLabel = new Label
		{
			Text = "Checking USB status, please wait...",
			Font = new Font("Segoe UI", 14f, FontStyle.Regular),
			TextAlign = ContentAlignment.MiddleCenter,
			Location = new Point(0, S(12)),
			Size = new Size(S(415), S(40))
		};
		base.Controls.Add(statusLabel);
		spinner = new LoadingSpinner();
		spinner.Location = new Point((base.ClientSize.Width - spinner.Width) / 2, S(63));
		base.Controls.Add(spinner);
		spinner.Start();
		yesButton = new Button
		{
			Text = "Yes",
			Size = new Size(S(100), S(35)),
			Font = new Font("Segoe UI", 11f),
			Visible = false
		};
		yesButton.Click += YesButton_Click;
		base.Controls.Add(yesButton);
		noButton = new Button
		{
			Text = "No",
			Size = new Size(S(100), S(35)),
			Font = new Font("Segoe UI", 11f),
			Visible = false
		};
		noButton.Click += delegate
		{
			Close();
		};
		base.Controls.Add(noButton);
		LinkLabel linkLabel = new LinkLabel
		{
			Text = "by @misha_803",
			Font = new Font("Segoe UI", 9f, FontStyle.Regular),
			AutoSize = true,
			LinkBehavior = LinkBehavior.NeverUnderline,
			LinkColor = Color.Gray,
			ActiveLinkColor = Color.FromArgb(0, 90, 160),
			VisitedLinkColor = Color.Gray,
			Anchor = (AnchorStyles.Bottom | AnchorStyles.Right)
		};
		base.Controls.Add(linkLabel);
		linkLabel.Location = new Point(base.ClientSize.Width - linkLabel.PreferredWidth - S(3), base.ClientSize.Height - linkLabel.PreferredHeight - S(3));
		linkLabel.LinkClicked += delegate
		{
			try
			{
				Process.Start(new ProcessStartInfo("https://t.me/misha_803")
				{
					UseShellExecute = true
				});
			}
			catch
			{
			}
		};
		ResumeLayout(performLayout: false);
		PerformLayout();
		base.Shown += MainForm_Shown;
	}

	private async void MainForm_Shown(object sender, EventArgs e)
	{
		await InitializeAsync();
	}

	private void MainForm_Resize(object sender, EventArgs e)
	{
		UpdateControlPositions();
	}

	protected override void OnLoad(EventArgs e)
	{
		base.OnLoad(e);
		CenterToScreen();
	}

	private void UpdateControlPositions()
	{
		int num = base.ClientSize.Height - S(50);
		int num2 = base.ClientSize.Width / 2;
		yesButton.Location = new Point(num2 - S(110), num);
		noButton.Location = new Point(num2 + S(10), num);
		if (spinner != null)
		{
			spinner.Location = new Point((base.ClientSize.Width - spinner.Width) / 2, S(80));
		}
	}

	private async Task InitializeAsync()
	{
		bool flag = await Task.Run(delegate
		{
			string[] source = new string[5] { "ACPI\\QCOM0597\\0", "ACPI\\QCOM0304\\0", "ACPI\\QCOM1A8B\\0", "ACPI\\QCOM0497\\0", "ACPI\\QCOM0897\\0" };
			foreach (ManagementBaseObject item in new ManagementObjectSearcher("root\\cimv2", "SELECT * FROM Win32_PnPEntity WHERE PNPClass LIKE 'USB%'").Get())
			{
				string value = item["DeviceID"]?.ToString() ?? "";
				if (source.Contains(value))
				{
					pDeviceID = value;
					break;
				}
			}
			return pDeviceID != null;
		});
		if (base.IsDisposed)
		{
			return;
		}
		spinner.Stop();
		if (!flag)
		{
			base.Size = new Size(S(350), S(160));
			CenterToScreen();
			using (Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("USB_Mode_Control_NEW.Resources.important.ico"))
			{
				if (stream != null)
				{
					base.Icon = new Icon(stream);
				}
			}
			iconBox.Visible = false;
			noButton.Text = "OK";
			noButton.Font = new Font("Segoe UI", 11f);
			noButton.Size = new Size(S(100), S(35));
			int num = base.ClientSize.Height - S(45);
			noButton.Location = new Point((base.ClientSize.Width - noButton.Width) / 2, num);
			noButton.Visible = true;
			yesButton.Visible = false;
			statusLabel.Text = "Your device is not supported!";
			statusLabel.Font = new Font("Segoe UI", 13f, FontStyle.Regular);
			statusLabel.TextAlign = ContentAlignment.MiddleCenter;
			statusLabel.Location = new Point(0, 0);
			statusLabel.Size = new Size(base.ClientSize.Width, num);
			SystemSounds.Hand.Play();
			return;
		}
		try
		{
			string name = "SYSTEM\\CurrentControlSet\\Enum\\" + pDeviceID + "\\Device Parameters";
			hKey = Registry.LocalMachine.OpenSubKey(name, writable: true);
			if (hKey == null)
			{
				throw new Exception("Registry key is null");
			}
		}
		catch (Exception ex)
		{
			spinner.Stop();
			ShowCustomMessageBox("Registry Error: " + ex.Message, "Error", MessageBoxButtons.OK, MessageBoxIcon.Hand, isImportant: true);
			Close();
			return;
		}
		string text;
		string text2;
		Icon icon;
		switch ((int)(hKey.GetValue("RoleSwitchMode") ?? ((object)(-1))))
		{
		case 1:
			text = "HOST mode";
			text2 = "switch to DEVICE mode";
			newRoleValue = 2;
			icon = LoadIconFromResource(iconResourceEnabled);
			break;
		case 2:
			text = "DEVICE mode";
			text2 = "switch to HOST mode";
			newRoleValue = 1;
			icon = LoadIconFromResource(iconResourceDisabled);
			break;
		default:
			text = "unknown state";
			text2 = "switch to HOST mode";
			newRoleValue = 1;
			icon = LoadIconFromResource(iconResourceDisabled);
			break;
		}
		base.Icon = icon;
		if (icon != null)
		{
			iconBox.Image = icon.ToBitmap();
		}
		iconBox.Visible = true;
		statusLabel.TextAlign = ContentAlignment.MiddleLeft;
		statusLabel.Location = new Point(S(80), S(20));
		statusLabel.Size = new Size(S(320), S(60));
		statusLabel.Font = new Font("Segoe UI", 12f, FontStyle.Regular);
		statusLabel.Text = "USB is currently in " + text + ".\nDo you want to " + text2 + "?";
		int num2 = base.ClientSize.Height - S(50);
		int num3 = base.ClientSize.Width / 2;
		yesButton.Location = new Point(num3 - S(110), num2);
		yesButton.Visible = true;
		noButton.Text = "No";
		noButton.Location = new Point(num3 + S(10), num2);
		noButton.Visible = true;
		SystemSounds.Question.Play();
	}

	private void SetRoleValue()
	{
		string path = Path.Combine(Path.GetTempPath(), "SetRoleValue.log");
		try
		{
			hKey.SetValue("RoleSwitchMode", newRoleValue, RegistryValueKind.DWord);
			string text = ((!Environment.Is64BitProcess) ? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "Sysnative", "pnputil.exe") : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), "pnputil.exe"));
			if (!File.Exists(text))
			{
				LogMessage("Error: File not found - " + text);
				throw new FileNotFoundException("File not found: " + text);
			}
			LogMessage("File found: " + text);
			LogMessage("Attempting to restart device: " + pDeviceID + " using " + text);
			using Process process = Process.Start(new ProcessStartInfo
			{
				FileName = text,
				Arguments = "/restart-device \"" + pDeviceID + "\"",
				UseShellExecute = false,
				CreateNoWindow = true,
				Verb = "runas"
			});
			if (process == null)
			{
				throw new Exception("Failed to start pnputil process.");
			}
			process.WaitForExit();
			if (process.ExitCode != 0)
			{
				LogMessage($"Error restarting device, Exit Code: {process.ExitCode}");
				throw new Exception($"Error restarting device (code {process.ExitCode}).");
			}
		}
		catch (Exception ex)
		{
			if (ENABLE_LOGGING)
			{
				File.AppendAllText(path, "Exception occurred: " + ex.Message + Environment.NewLine);
			}
			throw;
		}
	}

	private void YesButton_Click(object sender, EventArgs e)
	{
		try
		{
			SetRoleValue();
			string text = ((newRoleValue == 1) ? "HOST" : "DEVICE");
			ShowCustomMessageBox("USB mode successfully switched to " + text + ".", "USB Mode Control V9.4", MessageBoxButtons.OK, MessageBoxIcon.Asterisk, isImportant: false);
		}
		catch (Exception)
		{
			string text2 = ((newRoleValue == 1) ? "HOST" : "DEVICE");
			ShowCustomMessageBox("USB mode successfully switched to " + text2 + ", but USB restart failed. Please reboot manually to apply changes.", "USB Mode Control V9.4 - Warning", MessageBoxButtons.OK, MessageBoxIcon.Exclamation, isImportant: true, showRebootButton: true);
		}
		finally
		{
			Close();
		}
	}

	private void ShowCustomMessageBox(string message, string title, MessageBoxButtons buttons, MessageBoxIcon icon, bool isImportant, bool showRebootButton = false)
	{
		int num = S(340);
		int num2 = S(15);
		int num3 = num - num2 * 2;
		int num4 = TextRenderer.MeasureText(message, new Font("Segoe UI", 12f), new Size(num3, 0), TextFormatFlags.WordBreak).Height + S(120);
		if (num4 < S(160))
		{
			num4 = S(160);
		}
		Form messageBox = new Form
		{
			Text = title,
			StartPosition = FormStartPosition.CenterParent,
			Size = new Size(num, num4),
			FormBorderStyle = FormBorderStyle.FixedDialog,
			MaximizeBox = false,
			MinimizeBox = false,
			TopMost = true
		};
		using (Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(isImportant ? "USB_Mode_Control_NEW.Resources.important.ico" : "USB_Mode_Control_NEW.Resources.ICON.ico"))
		{
			if (stream != null)
			{
				messageBox.Icon = new Icon(stream);
			}
		}
		switch (icon)
		{
		case MessageBoxIcon.Asterisk:
			SystemSounds.Asterisk.Play();
			break;
		case MessageBoxIcon.Exclamation:
			SystemSounds.Asterisk.Play();
			break;
		case MessageBoxIcon.Hand:
			SystemSounds.Hand.Play();
			break;
		default:
			SystemSounds.Question.Play();
			break;
		}
		int num5 = messageBox.ClientSize.Height - S(60);
		Label value = new Label
		{
			Text = message,
			Font = new Font("Segoe UI", 12f, FontStyle.Regular),
			Location = new Point(0, 0),
			Size = new Size(messageBox.ClientSize.Width, num5),
			TextAlign = ContentAlignment.MiddleCenter,
			Padding = new Padding(S(10), S(10), S(10), 0)
		};
		messageBox.Controls.Add(value);
		int num6 = num5 + S(12);
		Button button2;
		if (showRebootButton)
		{
			Button button = new Button
			{
				Text = "Reboot Now",
				Size = new Size(S(110), S(35)),
				Font = new Font("Segoe UI", 10f),
				Location = new Point(messageBox.ClientSize.Width / 2 + S(5), num6)
			};
			button.Click += delegate
			{
				try
				{
					Process.Start(new ProcessStartInfo("shutdown", "/r /t 0")
					{
						UseShellExecute = false,
						CreateNoWindow = true,
						WindowStyle = ProcessWindowStyle.Hidden
					});
				}
				catch
				{
				}
				messageBox.Close();
			};
			messageBox.Controls.Add(button);
			button2 = new Button
			{
				Text = "OK",
				Size = new Size(S(100), S(35)),
				Font = new Font("Segoe UI", 10f),
				Location = new Point(messageBox.ClientSize.Width / 2 - S(105), num6)
			};
		}
		else
		{
			button2 = new Button
			{
				Text = "OK",
				Size = new Size(S(100), S(35)),
				Font = new Font("Segoe UI", 10f),
				Location = new Point((messageBox.ClientSize.Width - S(100)) / 2, num6)
			};
		}
		button2.Click += delegate
		{
			messageBox.Close();
		};
		messageBox.Controls.Add(button2);
		button2.TabIndex = 0;
		button2.Focus();
		messageBox.AcceptButton = button2;
		messageBox.ShowDialog();
	}

	private Icon LoadIconFromResource(string resourceName)
	{
		using Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(resourceName);
		return new Icon(stream);
	}

	private void LogMessage(string message)
	{
		if (!ENABLE_LOGGING)
		{
			return;
		}
		using StreamWriter streamWriter = new StreamWriter(Path.Combine(Environment.CurrentDirectory, "debug.log"), append: true);
		streamWriter.WriteLine($"{DateTime.Now}: {message}");
	}
}
public class LoadingSpinner : Control
{
	private Timer timer;

	private float startAngle;

	private float? _dpiScale;

	private int S(int value)
	{
		if (!_dpiScale.HasValue)
		{
			using Graphics graphics = Graphics.FromHwnd(IntPtr.Zero);
			_dpiScale = graphics.DpiX / 96f;
		}
		return (int)((float)value * _dpiScale.Value);
	}

	public LoadingSpinner()
	{
		DoubleBuffered = true;
		SetStyle(ControlStyles.UserPaint | ControlStyles.ResizeRedraw | ControlStyles.SupportsTransparentBackColor | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer, value: true);
		BackColor = Color.Transparent;
		base.Size = new Size(S(50), S(50));
		timer = new Timer();
		timer.Interval = 30;
		timer.Tick += delegate
		{
			startAngle += 8f;
			if (startAngle > 360f)
			{
				startAngle -= 360f;
			}
			Invalidate();
		};
	}

	public void Start()
	{
		timer.Start();
		base.Visible = true;
	}

	public void Stop()
	{
		timer.Stop();
		base.Visible = false;
	}

	protected override void OnPaint(PaintEventArgs e)
	{
		e.Graphics.SmoothingMode = SmoothingMode.HighQuality;
		using Pen pen = new Pen(Color.FromArgb(0, 120, 215), S(5));
		e.Graphics.DrawArc(pen, S(5), S(5), base.Width - S(12), base.Height - S(12), startAngle, 300f);
	}

	protected override void Dispose(bool disposing)
	{
		if (disposing && timer != null)
		{
			timer.Dispose();
		}
		base.Dispose(disposing);
	}
}
namespace USB_Mode_Control_NEW.Properties
{
	[GeneratedCode("System.Resources.Tools.StronglyTypedResourceBuilder", "17.0.0.0")]
	[DebuggerNonUserCode]
	[CompilerGenerated]
	internal class Resources
	{
		private static ResourceManager resourceMan;

		private static CultureInfo resourceCulture;

		[EditorBrowsable(EditorBrowsableState.Advanced)]
		internal static ResourceManager ResourceManager
		{
			get
			{
				if (resourceMan == null)
				{
					resourceMan = new ResourceManager("USB_Mode_Control_NEW.Properties.Resources", typeof(Resources).Assembly);
				}
				return resourceMan;
			}
		}

		[EditorBrowsable(EditorBrowsableState.Advanced)]
		internal static CultureInfo Culture
		{
			get
			{
				return resourceCulture;
			}
			set
			{
				resourceCulture = value;
			}
		}

		internal Resources()
		{
		}
	}
	[CompilerGenerated]
	[GeneratedCode("Microsoft.VisualStudio.Editors.SettingsDesigner.SettingsSingleFileGenerator", "17.14.0.0")]
	internal sealed class Settings : ApplicationSettingsBase
	{
		private static Settings defaultInstance = (Settings)SettingsBase.Synchronized(new Settings());

		public static Settings Default => defaultInstance;
	}
}
namespace USBHostModeControl
{
	internal static class Program
	{
		private const string MSG_TITLE = "USB Mode Control V9.4";

		[DllImport("user32.dll")]
		private static extern bool SetProcessDPIAware();

		[STAThread]
		private static void Main()
		{
			try
			{
				if (Environment.OSVersion.Version.Major >= 6)
				{
					SetProcessDPIAware();
				}
			}
			catch
			{
			}
			if (IsAdmin())
			{
				Application.EnableVisualStyles();
				Application.SetCompatibleTextRenderingDefault(defaultValue: false);
				Application.Run(new MainForm());
			}
			else
			{
				RunAsAdmin();
			}
		}

		private static bool IsAdmin()
		{
			return new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator);
		}

		private static void RunAsAdmin()
		{
			ProcessStartInfo startInfo = new ProcessStartInfo
			{
				UseShellExecute = true,
				WorkingDirectory = Environment.CurrentDirectory,
				FileName = Application.ExecutablePath,
				Verb = "runas"
			};
			try
			{
				Process.Start(startInfo);
			}
			catch
			{
				Application.Exit();
			}
			Application.Exit();
		}

		public static void ShowMessageBox(string title, string message, uint iconType = 0u)
		{
			MessageBox.Show(message, title, (MessageBoxButtons)iconType);
		}

		public static void FailedRoutine(int breakpoint)
		{
			MessageBox.Show($"FAILED! Breakpoint #{breakpoint}", "USB Mode Control V9.4", MessageBoxButtons.OK, MessageBoxIcon.Hand);
			Environment.Exit(1);
		}
	}
}
