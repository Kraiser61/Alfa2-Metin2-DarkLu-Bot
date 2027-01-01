// DarkLu - Alfa2 Metin2 Bot | Modern Dark-Graphite Online Installer (Zero CMD)
// Compiled with Windows built-in .NET Framework 4.x csc.exe (zero external dependencies)
using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using System.Collections.Generic;

[assembly: System.Reflection.AssemblyTitle("DarkLu Kurulum")]
[assembly: System.Reflection.AssemblyDescription("Alfa2 Metin2 - DarkLu Bot Çevrimiçi Kurulum Aracı")]
[assembly: System.Reflection.AssemblyProduct("Alfa2 Metin2 - DarkLu Bot")]
[assembly: System.Reflection.AssemblyVersion("4.1.8.0")]
[assembly: System.Reflection.AssemblyFileVersion("4.1.8.0")]

namespace DarkLuSetup
{
    internal static class Theme
    {
        public static readonly Color BgApp        = Color.FromArgb(18, 19, 22);     // #121316
        public static readonly Color BgCard       = Color.FromArgb(25, 27, 32);     // #191B20
        public static readonly Color BgInset      = Color.FromArgb(19, 21, 26);     // #13151A
        public static readonly Color BgTrack      = Color.FromArgb(14, 16, 20);     // #0E1014
        public static readonly Color BorderSubtle = Color.FromArgb(38, 41, 50);     // #262932
        public static readonly Color BorderFocus  = Color.FromArgb(56, 61, 74);     // #383D4A

        public static readonly Color TextPrimary   = Color.FromArgb(243, 244, 246); // #F3F4F6
        public static readonly Color TextSecondary = Color.FromArgb(164, 170, 184); // #A4AAB8
        public static readonly Color TextMuted     = Color.FromArgb(118, 124, 139); // #767C8B

        public static readonly Color AccentGreen    = Color.FromArgb(31, 138, 91);  // #1F8A5B
        public static readonly Color AccentGreenHov = Color.FromArgb(37, 157, 104); // #259D68
        public static readonly Color AccentGreenTxt = Color.FromArgb(110, 231, 183);// #6EE7B7

        public static readonly Color AccentBlue     = Color.FromArgb(46, 103, 178); // #2E67B2
        public static readonly Color AccentBlueBg   = Color.FromArgb(27, 50, 82);   // #1B3252
        public static readonly Color AccentBlueTxt  = Color.FromArgb(147, 197, 253);// #93C5FD

        public static readonly Color AccentRed      = Color.FromArgb(189, 59, 59);  // #BD3B3B
        public static readonly Color AccentRedTxt   = Color.FromArgb(252, 165, 165);// #FCA5A5

        public static readonly Color BtnSecBg       = Color.FromArgb(35, 38, 46);   // #23262E
        public static readonly Color BtnSecHov      = Color.FromArgb(44, 48, 59);   // #2C303B

        public static Font PickFont(float size, FontStyle style)
        {
            try
            {
                using (var test = new Font("Segoe UI Variable Text", size, style))
                {
                    if (test.Name.IndexOf("Segoe UI Variable", StringComparison.OrdinalIgnoreCase) >= 0)
                        return new Font("Segoe UI Variable Text", size, style);
                }
            }
            catch { }
            return new Font("Segoe UI", size, style);
        }

        public static GraphicsPath RoundedRect(Rectangle rect, int radius)
        {
            int d = radius * 2;
            var path = new GraphicsPath();
            if (radius <= 0) { path.AddRectangle(rect); return path; }
            path.AddArc(rect.X, rect.Y, d, d, 180, 90);
            path.AddArc(rect.Right - d, rect.Y, d, d, 270, 90);
            path.AddArc(rect.Right - d, rect.Bottom - d, d, d, 0, 90);
            path.AddArc(rect.X, rect.Bottom - d, d, d, 90, 90);
            path.CloseFigure();
            return path;
        }
    }

    internal sealed class CardPanel : Panel
    {
        public Color FillColor { get; set; }
        public Color BorderColor { get; set; }
        public int CornerRadius { get; set; }

        public CardPanel()
        {
            DoubleBuffered = true;
            FillColor = Theme.BgCard;
            BorderColor = Theme.BorderSubtle;
            CornerRadius = 10;
            BackColor = Color.Transparent;
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            var rect = new Rectangle(0, 0, Width - 1, Height - 1);
            using (var path = Theme.RoundedRect(rect, CornerRadius))
            using (var br = new SolidBrush(FillColor))
            using (var pen = new Pen(BorderColor, 1f))
            {
                e.Graphics.FillPath(br, path);
                e.Graphics.DrawPath(pen, path);
            }
        }
    }

    internal sealed class FlatRoundButton : Control
    {
        public Color NormalBg { get; set; }
        public Color HoverBg { get; set; }
        public Color BorderColor { get; set; }
        public Color TextColor { get; set; }
        public int CornerRadius { get; set; }
        private bool _hover;
        private bool _pressed;

        public FlatRoundButton()
        {
            DoubleBuffered = true;
            Cursor = Cursors.Hand;
            NormalBg = Theme.BtnSecBg;
            HoverBg = Theme.BtnSecHov;
            BorderColor = Theme.BorderFocus;
            TextColor = Theme.TextPrimary;
            CornerRadius = 7;
            Font = Theme.PickFont(9.2f, FontStyle.Bold);
            Size = new Size(120, 36);
            SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.SupportsTransparentBackColor, true);
            BackColor = Color.Transparent;
        }

        protected override void OnMouseEnter(EventArgs e) { _hover = true; Invalidate(); base.OnMouseEnter(e); }
        protected override void OnMouseLeave(EventArgs e) { _hover = false; _pressed = false; Invalidate(); base.OnMouseLeave(e); }
        protected override void OnMouseDown(MouseEventArgs e) { if (e.Button == MouseButtons.Left) { _pressed = true; Invalidate(); } base.OnMouseDown(e); }
        protected override void OnMouseUp(MouseEventArgs e) { _pressed = false; Invalidate(); base.OnMouseUp(e); }
        protected override void OnEnabledChanged(EventArgs e) { Cursor = Enabled ? Cursors.Hand : Cursors.Default; Invalidate(); base.OnEnabledChanged(e); }

        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            var rect = new Rectangle(0, 0, Width - 1, Height - 1);
            Color bg = !Enabled ? Color.FromArgb(30, 33, 40) : (_pressed ? ControlPaint.Dark(NormalBg, 0.08f) : (_hover ? HoverBg : NormalBg));
            Color fg = !Enabled ? Theme.TextMuted : TextColor;
            using (var path = Theme.RoundedRect(rect, CornerRadius))
            using (var br = new SolidBrush(bg))
            using (var pen = new Pen(BorderColor == Color.Transparent ? bg : BorderColor, 1f))
            {
                e.Graphics.FillPath(br, path);
                if (BorderColor != Color.Transparent)
                    e.Graphics.DrawPath(pen, path);
            }
            TextRenderer.DrawText(e.Graphics, Text, Font, new Rectangle(0, 0, Width, Height), fg,
                TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.SingleLine);
        }
    }

    internal sealed class SmoothProgressBar : Control
    {
        private float _value;
        public float Value
        {
            get { return _value; }
            set { _value = Math.Max(0f, Math.Min(100f, value)); Invalidate(); }
        }
        public Color BarColor { get; set; }

        public SmoothProgressBar()
        {
            DoubleBuffered = true;
            BarColor = Theme.AccentGreen;
            Height = 12;
            BackColor = Theme.BgCard;
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            var track = new Rectangle(0, 0, Width - 1, Height - 1);
            using (var tPath = Theme.RoundedRect(track, 5))
            using (var tBr = new SolidBrush(Theme.BgTrack))
            using (var tPen = new Pen(Theme.BorderFocus, 1f))
            {
                e.Graphics.FillPath(tBr, tPath);
                if (_value > 0.2f)
                {
                    int fw = Math.Max(8, (int)Math.Round((Width - 2) * (_value / 100f)));
                    var fill = new Rectangle(1, 1, Math.Min(Width - 2, fw), Height - 2);
                    using (var fPath = Theme.RoundedRect(fill, 4))
                    using (var fBr = new SolidBrush(BarColor))
                    {
                        e.Graphics.FillPath(fBr, fPath);
                    }
                }
                e.Graphics.DrawPath(tPen, tPath);
            }
        }
    }

    internal sealed class SetupForm : Form
    {
        private const string RepoSlug = "Kraiser61/Alfa2-Metin2-DarkLu-Bot";
        private const string RuntimeZipUrl = "https://github.com/" + RepoSlug + "/releases/download/runtime-v1/darklu_runtime_v1.zip";
        private const string VersionJsonUrl = "https://github.com/" + RepoSlug + "/releases/latest/download/version.json";

        private readonly Icon _appIcon;
        private readonly TextBox _txtPath;
        private readonly FlatRoundButton _btnBrowse;
        private readonly CheckBox _chkShortcut;
        private readonly CheckBox _chkLaunch;
        private readonly Label _lblBadge;
        private readonly CardPanel _infoCard;
        private readonly Label _lblStage;
        private readonly Label _lblDetail;
        private readonly Label _lblPct;
        private readonly SmoothProgressBar _progress;
        private readonly Label _lblSubStage;
        private readonly Label _lblSubPct;
        private readonly SmoothProgressBar _subProgress;
        private readonly Panel _featuresPanel;
        private readonly Panel _progressPanel;
        private readonly CardPanel _logCard;
        private readonly TextBox _txtLog;
        private readonly FlatRoundButton _btnCancel;
        private readonly FlatRoundButton _btnPrimary;
        private DateTime _lastLogUpdate = DateTime.MinValue;
        private string _lastPipSummary = "";

        private CancellationTokenSource _cts;
        private bool _installing;
        private bool _finished;
        private string _installedDir = "";

        // Silent (CLI) install mode: DarkLu_Setup.exe --silent "C:\path\to\DarkLu"
        public bool SilentMode;
        public string SilentDir = "";
        public bool SilentSuccess;
        public string SilentError = "";

        [DllImport("dwmapi.dll")]
        private static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int val, int size);

        [DllImport("user32.dll")]
        private static extern bool SetProcessDPIAware();

        public SetupForm()
        {
            Text = "DarkLu Kurulum — Alfa2 Metin2 Bot";
            ClientSize = new Size(520, 386);
            FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Theme.BgApp;
            ForeColor = Theme.TextPrimary;
            Font = Theme.PickFont(9.5f, FontStyle.Regular);
            DoubleBuffered = true;

            try
            {
                _appIcon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
                if (_appIcon != null) Icon = _appIcon;
            }
            catch { }

            string defaultDir = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "DarkLu");

            // Header bar (Icon + Title + Badge)
            var picIcon = new PictureBox
            {
                Location = new Point(22, 20),
                Size = new Size(44, 44),
                SizeMode = PictureBoxSizeMode.Zoom,
                BackColor = Color.Transparent
            };
            if (_appIcon != null)
            {
                try { picIcon.Image = _appIcon.ToBitmap(); } catch { }
            }
            Controls.Add(picIcon);

            var lblTitle = new Label
            {
                Text = "DarkLu Kurulum",
                Location = new Point(78, 21),
                Size = new Size(290, 26),
                Font = Theme.PickFont(15f, FontStyle.Bold),
                ForeColor = Theme.TextPrimary,
                BackColor = Color.Transparent
            };
            Controls.Add(lblTitle);

            var lblSub = new Label
            {
                Text = "Alfa2 Metin2 Bot",
                Location = new Point(79, 47),
                Size = new Size(320, 20),
                Font = Theme.PickFont(9.0f, FontStyle.Regular),
                ForeColor = Theme.TextSecondary,
                BackColor = Color.Transparent
            };
            Controls.Add(lblSub);

            _lblBadge = new Label
            {
                Text = "v4",
                Location = new Point(448, 28),
                Size = new Size(50, 24),
                TextAlign = ContentAlignment.MiddleCenter,
                Font = new Font("Consolas", 8.8f, FontStyle.Bold),
                ForeColor = Theme.AccentBlueTxt,
                BackColor = Theme.AccentBlueBg
            };
            Controls.Add(_lblBadge);

            // Card 1: Install Location + Options
            var pathCard = new CardPanel
            {
                Location = new Point(20, 82),
                Size = new Size(480, 114)
            };
            Controls.Add(pathCard);

            var lblPathTitle = new Label
            {
                Text = "Kurulum Klasörü",
                Location = new Point(16, 13),
                Size = new Size(240, 18),
                Font = Theme.PickFont(9f, FontStyle.Bold),
                ForeColor = Theme.TextSecondary,
                BackColor = Theme.BgCard
            };
            pathCard.Controls.Add(lblPathTitle);

            var pathInset = new CardPanel
            {
                Location = new Point(16, 36),
                Size = new Size(364, 34),
                FillColor = Theme.BgInset,
                BorderColor = Theme.BorderFocus,
                CornerRadius = 6
            };
            pathCard.Controls.Add(pathInset);

            _txtPath = new TextBox
            {
                Text = defaultDir,
                Location = new Point(10, 8),
                Size = new Size(344, 20),
                BorderStyle = BorderStyle.None,
                BackColor = Theme.BgInset,
                ForeColor = Theme.TextPrimary,
                Font = Theme.PickFont(9.2f, FontStyle.Regular)
            };
            pathInset.Controls.Add(_txtPath);

            _btnBrowse = new FlatRoundButton
            {
                Text = "Gözat",
                Location = new Point(388, 36),
                Size = new Size(76, 34),
                NormalBg = Theme.BtnSecBg,
                HoverBg = Theme.BtnSecHov,
                BorderColor = Theme.BorderFocus
            };
            _btnBrowse.Click += OnBrowse;
            pathCard.Controls.Add(_btnBrowse);

            _chkShortcut = new CheckBox
            {
                Text = "Masaüstüne kısayol oluştur",
                Checked = true,
                Location = new Point(17, 81),
                Size = new Size(215, 22),
                ForeColor = Theme.TextSecondary,
                BackColor = Theme.BgCard,
                Font = Theme.PickFont(8.8f, FontStyle.Regular),
                Cursor = Cursors.Hand
            };
            pathCard.Controls.Add(_chkShortcut);

            _chkLaunch = new CheckBox
            {
                Text = "Kurulum bitince uygulamayı aç",
                Checked = true,
                Location = new Point(242, 81),
                Size = new Size(225, 22),
                ForeColor = Theme.TextSecondary,
                BackColor = Theme.BgCard,
                Font = Theme.PickFont(8.8f, FontStyle.Regular),
                Cursor = Cursors.Hand
            };
            pathCard.Controls.Add(_chkLaunch);

            // Card 2: Feature Summary (idle) / Live Progress (installing)
            _infoCard = new CardPanel
            {
                Location = new Point(20, 210),
                Size = new Size(480, 108)
            };
            Controls.Add(_infoCard);

            _featuresPanel = new Panel
            {
                Location = new Point(16, 12),
                Size = new Size(448, 84),
                BackColor = Theme.BgCard
            };
            _infoCard.Controls.Add(_featuresPanel);

            string[] bullets = new[]
            {
                "Metin taşlarını otomatik tarar, bulur ve keser.",
                "Takılma, duvar ve dolu metin durumlarında otomatik yön değiştirir.",
                "Bot kontrol çıkınca durup uyarır, çözünce devam eder."
            };
            for (int i = 0; i < bullets.Length; i++)
            {
                var dot = new Label
                {
                    Text = "●",
                    Location = new Point(2, 4 + i * 26),
                    Size = new Size(16, 20),
                    Font = new Font("Segoe UI", 7.5f, FontStyle.Regular),
                    ForeColor = Theme.AccentGreenTxt,
                    BackColor = Theme.BgCard
                };
                var txt = new Label
                {
                    Text = bullets[i],
                    Location = new Point(20, 2 + i * 26),
                    Size = new Size(428, 22),
                    Font = Theme.PickFont(8.8f, FontStyle.Regular),
                    ForeColor = Theme.TextSecondary,
                    BackColor = Theme.BgCard
                };
                _featuresPanel.Controls.Add(dot);
                _featuresPanel.Controls.Add(txt);
            }

            _progressPanel = new Panel
            {
                Location = new Point(16, 12),
                Size = new Size(448, 116),
                BackColor = Theme.BgCard,
                Visible = false
            };
            _infoCard.Controls.Add(_progressPanel);

            // Row 1: Overall progress (TOPLAM)
            _lblStage = new Label
            {
                Text = "Kuruluma hazırlanıyor...",
                Location = new Point(0, 2),
                Size = new Size(375, 22),
                Font = Theme.PickFont(9.8f, FontStyle.Bold),
                ForeColor = Theme.TextPrimary,
                BackColor = Theme.BgCard
            };
            _progressPanel.Controls.Add(_lblStage);

            _lblPct = new Label
            {
                Text = "%0",
                Location = new Point(386, 2),
                Size = new Size(60, 22),
                TextAlign = ContentAlignment.MiddleCenter,
                Font = new Font("Consolas", 8.8f, FontStyle.Bold),
                ForeColor = Theme.AccentGreenTxt,
                BackColor = Theme.BgInset
            };
            _progressPanel.Controls.Add(_lblPct);

            _progress = new SmoothProgressBar
            {
                Location = new Point(0, 28),
                Size = new Size(446, 12),
                Value = 0f
            };
            _progressPanel.Controls.Add(_progress);

            // Row 2: Active file/package sub-progress (e.g. PyTorch CUDA %70 — 1.7 / 2.5 GB)
            _lblSubStage = new Label
            {
                Text = "Aktif işlem bekleniyor...",
                Location = new Point(0, 50),
                Size = new Size(375, 19),
                Font = Theme.PickFont(8.2f, FontStyle.Bold),
                ForeColor = Theme.AccentBlueTxt,
                BackColor = Theme.BgCard
            };
            _progressPanel.Controls.Add(_lblSubStage);

            _lblSubPct = new Label
            {
                Text = "—",
                Location = new Point(386, 49),
                Size = new Size(60, 19),
                TextAlign = ContentAlignment.MiddleCenter,
                Font = new Font("Consolas", 8.2f, FontStyle.Bold),
                ForeColor = Theme.AccentBlueTxt,
                BackColor = Theme.AccentBlueBg
            };
            _progressPanel.Controls.Add(_lblSubPct);

            _subProgress = new SmoothProgressBar
            {
                Location = new Point(0, 72),
                Size = new Size(446, 8),
                Value = 0f,
                BarColor = Theme.AccentBlue
            };
            _progressPanel.Controls.Add(_subProgress);

            // Row 3: Detail text line
            _lblDetail = new Label
            {
                Text = "Lütfen bekleyin, kurulum penceresini kapatmayın.",
                Location = new Point(0, 88),
                Size = new Size(446, 20),
                Font = Theme.PickFont(8.2f, FontStyle.Regular),
                ForeColor = Theme.TextSecondary,
                BackColor = Theme.BgCard
            };
            _progressPanel.Controls.Add(_lblDetail);

            // Live Setup Summary Log Panel (revealed when installation starts)
            _logCard = new CardPanel
            {
                Location = new Point(20, 364),
                Size = new Size(480, 148),
                Visible = false
            };
            Controls.Add(_logCard);

            var lblLogTitle = new Label
            {
                Text = "Kurulum Günlüğü (Canlı Özet)",
                Location = new Point(14, 9),
                Size = new Size(320, 18),
                Font = Theme.PickFont(8.2f, FontStyle.Bold),
                ForeColor = Theme.TextMuted,
                BackColor = Theme.BgCard
            };
            _logCard.Controls.Add(lblLogTitle);

            var logInset = new CardPanel
            {
                Location = new Point(12, 30),
                Size = new Size(456, 104),
                FillColor = Theme.BgInset,
                BorderColor = Theme.BorderFocus,
                CornerRadius = 6
            };
            _logCard.Controls.Add(logInset);

            _txtLog = new TextBox
            {
                Location = new Point(8, 6),
                Size = new Size(440, 92),
                Multiline = true,
                ReadOnly = true,
                WordWrap = true,
                ScrollBars = ScrollBars.Vertical,
                BorderStyle = BorderStyle.None,
                BackColor = Theme.BgInset,
                ForeColor = Theme.TextSecondary,
                Font = new Font("Consolas", 8.0f, FontStyle.Regular),
                TabStop = false
            };
            logInset.Controls.Add(_txtLog);

            // Footer (clean, minimal)
            _btnCancel = new FlatRoundButton
            {
                Text = "Kapat",
                Location = new Point(276, 333),
                Size = new Size(88, 36),
                NormalBg = Theme.BtnSecBg,
                HoverBg = Theme.BtnSecHov,
                BorderColor = Theme.BorderFocus
            };
            _btnCancel.Click += OnCancelOrClose;
            Controls.Add(_btnCancel);

            _btnPrimary = new FlatRoundButton
            {
                Text = "Kurulumu Başlat",
                Location = new Point(372, 333),
                Size = new Size(128, 36),
                NormalBg = Theme.AccentGreen,
                HoverBg = Theme.AccentGreenHov,
                BorderColor = Color.Transparent,
                TextColor = Color.White
            };
            _btnPrimary.Click += OnPrimaryClick;
            Controls.Add(_btnPrimary);

            Load += (s, e) =>
            {
                EnableDarkTitleBar();
                _txtPath.SelectionStart = _txtPath.Text.Length;
                _txtPath.SelectionLength = 0;
                _btnPrimary.Focus();
            };
            FormClosing += (s, e) =>
            {
                if (_installing && _cts != null)
                {
                    var ans = MessageBox.Show(
                        this,
                        "Kurulum devam ediyor. İptal edip kapatmak istiyor musunuz?",
                        "DarkLu Kurulum",
                        MessageBoxButtons.YesNo,
                        MessageBoxIcon.Warning);
                    if (ans != DialogResult.Yes) { e.Cancel = true; return; }
                    _cts.Cancel();
                }
            };
            Shown += async (s, e) =>
            {
                if (!SilentMode) return;
                string tempDir = Path.Combine(Path.GetTempPath(), "darklu_setup_" + Guid.NewGuid().ToString("N").Substring(0, 10));
                string logPath = Path.Combine(Path.GetTempPath(), "darklu_setup_silent.log");
                try
                {
                    await Task.Run(() => RunInstall(SilentDir, tempDir, false, CancellationToken.None));
                    SilentSuccess = true;
                    try { File.WriteAllText(logPath, "OK " + SilentDir, new UTF8Encoding(false)); } catch { }
                }
                catch (Exception ex)
                {
                    SilentError = ex.Message;
                    try { File.WriteAllText(logPath, "FAIL " + ex.ToString(), new UTF8Encoding(false)); } catch { }
                }
                finally
                {
                    try { if (Directory.Exists(tempDir)) Directory.Delete(tempDir, true); } catch { }
                }
                Close();
            };
        }

        private void EnableDarkTitleBar()
        {
            try
            {
                int val = 1;
                if (DwmSetWindowAttribute(Handle, 20, ref val, sizeof(int)) != 0)
                    DwmSetWindowAttribute(Handle, 19, ref val, sizeof(int));
            }
            catch { }
        }

        private void OnBrowse(object sender, EventArgs e)
        {
            using (var dlg = new FolderBrowserDialog())
            {
                dlg.Description = "DarkLu kurulum klasörünü seçin";
                dlg.SelectedPath = _txtPath.Text;
                if (dlg.ShowDialog(this) == DialogResult.OK)
                {
                    string picked = dlg.SelectedPath;
                    if (!picked.EndsWith("DarkLu", StringComparison.OrdinalIgnoreCase))
                        picked = Path.Combine(picked, "DarkLu");
                    _txtPath.Text = picked;
                }
            }
        }

        private void OnCancelOrClose(object sender, EventArgs e)
        {
            if (_installing && _cts != null)
            {
                _btnCancel.Enabled = false;
                _lblDetail.Text = "Kurulum iptal ediliyor...";
                _cts.Cancel();
                return;
            }
            Close();
        }

        private async void OnPrimaryClick(object sender, EventArgs e)
        {
            if (_finished)
            {
                LaunchApp(_installedDir);
                Close();
                return;
            }
            if (_installing) return;

            string targetDir = _txtPath.Text.Trim();
            if (string.IsNullOrEmpty(targetDir))
            {
                MessageBox.Show(this, "Lütfen geçerli bir kurulum klasörü seçin.", "DarkLu Kurulum",
                    MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }

            _installing = true;
            _cts = new CancellationTokenSource();
            _txtPath.Enabled = false;
            _btnBrowse.Enabled = false;
            _chkShortcut.Enabled = false;
            _chkLaunch.Enabled = false;
            _btnPrimary.Enabled = false;
            _btnCancel.Text = "İptal";
            _featuresPanel.Visible = false;
            _progressPanel.Visible = true;
            _txtLog.Clear();
            _lastPipSummary = "";
            ShowLogPanel(true);
            AppendLog("Kurulum başlatıldı: " + targetDir);
            _progress.BarColor = Theme.AccentGreen;
            _lblPct.ForeColor = Theme.AccentGreenTxt;

            bool makeShortcut = _chkShortcut.Checked;
            bool autoLaunch = _chkLaunch.Checked;
            string tempDir = Path.Combine(Path.GetTempPath(), "darklu_setup_" + Guid.NewGuid().ToString("N").Substring(0, 10));

            try
            {
                await Task.Run(() => RunInstall(targetDir, tempDir, makeShortcut, _cts.Token));

                _installedDir = targetDir;
                _installing = false;
                _finished = true;
                UpdateProgress(100f, "Kurulum tamamlandı!", "DarkLu kullanıma hazır. İyi oyunlar!");
                UpdateSubProgress(100f, "Tüm bileşenler kuruldu", "%100", Theme.AccentGreen);
                _btnPrimary.Text = "Uygulamayı Aç";
                _btnPrimary.Enabled = true;
                _btnCancel.Text = "Kapat";
                _btnCancel.Enabled = true;
                _lblBadge.Text = "HAZIR";
                _lblBadge.ForeColor = Theme.AccentGreenTxt;
                _lblBadge.BackColor = Color.FromArgb(22, 59, 43);

                if (autoLaunch)
                {
                    await Task.Delay(700);
                    LaunchApp(targetDir);
                    Close();
                }
            }
            catch (OperationCanceledException)
            {
                _installing = false;
                _progress.BarColor = Theme.AccentBlue;
                _lblStage.Text = "Kurulum iptal edildi";
                _lblDetail.Text = "İstediğiniz zaman tekrar başlatabilirsiniz.";
                RestoreIdleButtons();
            }
            catch (Exception ex)
            {
                _installing = false;
                _progress.BarColor = Theme.AccentRed;
                _lblPct.ForeColor = Theme.AccentRedTxt;
                _lblStage.Text = "Kurulum başarısız oldu";
                _lblDetail.Text = ex.Message;
                RestoreIdleButtons();
            }
            finally
            {
                try { if (Directory.Exists(tempDir)) Directory.Delete(tempDir, true); } catch { }
                if (_cts != null) { _cts.Dispose(); _cts = null; }
            }
        }

        private void RestoreIdleButtons()
        {
            _txtPath.Enabled = true;
            _btnBrowse.Enabled = true;
            _chkShortcut.Enabled = true;
            _chkLaunch.Enabled = true;
            _btnPrimary.Enabled = true;
            _btnPrimary.Text = "Tekrar Dene";
            _btnCancel.Text = "Kapat";
            _btnCancel.Enabled = true;
        }

        private void ShowLogPanel(bool visible)
        {
            if (IsDisposed) return;
            if (InvokeRequired)
            {
                BeginInvoke(new Action(() => ShowLogPanel(visible)));
                return;
            }
            _logCard.Visible = visible;
            if (visible)
            {
                _infoCard.Size = new Size(480, 142);
                _logCard.Location = new Point(20, 364);
                ClientSize = new Size(520, 574);
                _btnCancel.Location = new Point(276, 524);
                _btnPrimary.Location = new Point(372, 524);
            }
            else
            {
                _infoCard.Size = new Size(480, 108);
                ClientSize = new Size(520, 386);
                _btnCancel.Location = new Point(276, 333);
                _btnPrimary.Location = new Point(372, 333);
            }
        }

        private void AppendLog(string message)
        {
            if (IsDisposed || string.IsNullOrWhiteSpace(message)) return;
            string line = "[" + DateTime.Now.ToString("HH:mm:ss") + "] " + message.Trim();
            if (InvokeRequired)
            {
                BeginInvoke(new Action(() => AppendLogDirect(line)));
                return;
            }
            AppendLogDirect(line);
        }

        private void AppendLogDirect(string line)
        {
            if (IsDisposed || _txtLog == null) return;
            if (_txtLog.TextLength > 18000)
            {
                string cur = _txtLog.Text;
                _txtLog.Text = cur.Substring(Math.Max(0, cur.Length - 10000));
            }
            if (_txtLog.TextLength > 0)
                _txtLog.AppendText(Environment.NewLine);
            _txtLog.AppendText(line);
            _txtLog.SelectionStart = _txtLog.TextLength;
            _txtLog.ScrollToCaret();
            _lastLogUpdate = DateTime.UtcNow;
        }

        private void HandlePipLine(string raw)
        {
            if (string.IsNullOrWhiteSpace(raw)) return;
            string t = raw.Trim();
            // Skip noisy pip progress bars / notice lines / already satisfied spam
            if (t.StartsWith("Requirement already satisfied:", StringComparison.OrdinalIgnoreCase)) return;
            if (t.StartsWith("[notice]", StringComparison.OrdinalIgnoreCase)) return;
            if (t.StartsWith("Looking in indexes:", StringComparison.OrdinalIgnoreCase)) return;

            string summary = null;
            if (t.StartsWith("Downloading ", StringComparison.OrdinalIgnoreCase))
            {
                string rest = t.Substring(12).Trim();
                int sp = rest.IndexOf(' ');
                if (sp > 0) rest = rest.Substring(0, sp) + " " + rest.Substring(sp + 1);
                summary = "İndiriliyor: " + rest;
            }
            else if (t.StartsWith("Collecting ", StringComparison.OrdinalIgnoreCase))
            {
                summary = "Paket hazırlanıyor: " + t.Substring(11).Trim();
            }
            else if (t.StartsWith("Using cached ", StringComparison.OrdinalIgnoreCase))
            {
                summary = "Önbellekten alınıyor: " + t.Substring(13).Trim();
            }
            else if (t.StartsWith("Installing collected packages:", StringComparison.OrdinalIgnoreCase))
            {
                string pkgs = t.Substring(30).Trim();
                if (pkgs.Length > 110) pkgs = pkgs.Substring(0, 107) + "...";
                summary = "Kuruluyor: " + pkgs;
            }
            else if (t.StartsWith("Successfully installed ", StringComparison.OrdinalIgnoreCase))
            {
                string pkgs = t.Substring(23).Trim();
                if (pkgs.Length > 110) pkgs = pkgs.Substring(0, 107) + "...";
                summary = "Tamamlandı: " + pkgs;
            }
            else if (t.StartsWith("Successfully uninstalled ", StringComparison.OrdinalIgnoreCase))
            {
                summary = "Eski paket temizlendi: " + t.Substring(25).Trim();
            }
            else if (t.StartsWith("Uninstalling ", StringComparison.OrdinalIgnoreCase))
            {
                summary = "Kaldırılıyor: " + t.Substring(13).Trim();
            }
            else if (t.StartsWith("ERROR:", StringComparison.OrdinalIgnoreCase) ||
                     t.StartsWith("WARNING:", StringComparison.OrdinalIgnoreCase))
            {
                summary = t;
            }

            if (summary != null && !string.Equals(summary, _lastPipSummary, StringComparison.Ordinal))
            {
                _lastPipSummary = summary;
                AppendLog(summary);
                string detailText = summary.Length > 72 ? summary.Substring(0, 69) + "..." : summary;
                UpdateProgress(_progress.Value, null, detailText);
                if (summary.StartsWith("İndiriliyor:", StringComparison.Ordinal) ||
                    summary.StartsWith("Kuruluyor:", StringComparison.Ordinal) ||
                    summary.StartsWith("Paket hazırlanıyor:", StringComparison.Ordinal))
                {
                    string subTxt = summary.Length > 54 ? summary.Substring(0, 51) + "..." : summary;
                    UpdateSubProgress(_subProgress.Value, subTxt, null);
                }
            }
        }

        private void UpdateSubProgress(float pct, string subStage, string pctText = null, Color? barColor = null)
        {
            if (IsDisposed) return;
            if (InvokeRequired)
            {
                BeginInvoke(new Action(() => UpdateSubProgress(pct, subStage, pctText, barColor)));
                return;
            }
            if (barColor.HasValue) _subProgress.BarColor = barColor.Value;
            _subProgress.Value = pct;
            _lblSubPct.Text = pctText ?? ("%" + ((int)Math.Round(Math.Max(0f, Math.Min(100f, pct)))).ToString());
            if (subStage != null) _lblSubStage.Text = subStage;
        }

        private void UpdateProgress(float pct, string stage, string detail)
        {
            if (IsDisposed) return;
            if (InvokeRequired)
            {
                BeginInvoke(new Action(() => UpdateProgress(pct, stage, detail)));
                return;
            }
            _progress.Value = pct;
            _lblPct.Text = "%" + ((int)Math.Round(Math.Max(0f, Math.Min(100f, pct)))).ToString();
            if (stage != null) _lblStage.Text = stage;
            if (detail != null) _lblDetail.Text = detail;
        }

        private void RunInstall(string targetDir, string tempDir, bool makeShortcut, CancellationToken ct)
        {
            ServicePointManager.SecurityProtocol = (SecurityProtocolType)3072 | (SecurityProtocolType)768;
            Directory.CreateDirectory(targetDir);
            Directory.CreateDirectory(tempDir);

            // 0. Pre-flight: close any running DarkLu instance inside targetDir & check VC++ / disk space
            CloseRunningTargetProcesses(targetDir);
            CheckVcRedistWarning();
            bool hasNvidia = CheckHasNvidia();
            CheckDiskSpace(targetDir, tempDir, hasNvidia);

            // 1. Download runtime (.python311 + models + templates)
            bool hasRuntime = File.Exists(Path.Combine(targetDir, ".python311", "python.exe"))
                           && File.Exists(Path.Combine(targetDir, "models", "genel.onnx"))
                           && File.Exists(Path.Combine(targetDir, "models", "kizil_orman.onnx"))
                           && File.Exists(Path.Combine(targetDir, "templates", "panel_ix.png"));
            if (!hasRuntime)
            {
                string rtZip = Path.Combine(tempDir, "darklu_runtime.zip");
                UpdateProgress(3f, "Gerekli dosyalar indiriliyor...", "Sunucuya bağlanılıyor...");
                AppendLog("Runtime paketi indiriliyor (~44 MB)...");
                DownloadFile(RuntimeZipUrl, rtZip, 3f, 44f, "Gerekli dosyalar indiriliyor...", ct, "Runtime paketi");

                UpdateProgress(45f, "Dosyalar hazırlanıyor...", "Lütfen bekleyin...");
                UpdateSubProgress(100f, "Runtime arşivi açılıyor...", "Açılıyor");
                AppendLog("Runtime paketi çıkarılıyor...");
                SafeExtractZip(rtZip, targetDir, ct);
                AppendLog("Runtime dosyaları hazır.");
            }
            else
            {
                UpdateProgress(48f, "Mevcut dosyalar bulundu", "Güncel sürüm alınıyor...");
                AppendLog("Mevcut runtime ve model dosyaları sağlam, tekrar indirilmedi.");
            }

            ct.ThrowIfCancellationRequested();

            // 2. Fetch latest version.json and patch zip
            UpdateProgress(50f, "Son sürüm kontrol ediliyor...", "Bağlantı kuruluyor...");
            AppendLog("GitHub'dan en son sürüm kontrol ediliyor...");
            string cbUrl = VersionJsonUrl + "?_cb=" + DateTimeOffset.UtcNow.ToUnixTimeSeconds();
            string manifestJson = DownloadString(cbUrl);
            var serializer = new JavaScriptSerializer();
            var manifest = serializer.Deserialize<Dictionary<string, object>>(manifestJson);
            if (manifest == null || !manifest.ContainsKey("zip_url"))
                throw new Exception("Sürüm bilgisi alınamadı. İnternet bağlantınızı kontrol edin.");

            string remoteVer = manifest.ContainsKey("version") ? Convert.ToString(manifest["version"]) : "4.1.8";
            string patchUrl = Convert.ToString(manifest["zip_url"]);
            string expectedHash = manifest.ContainsKey("sha256") ? Convert.ToString(manifest["sha256"]).Trim().ToUpperInvariant() : "";

            AppendLog("Bulunan sürüm: v" + remoteVer + " — uygulama indiriliyor...");
            string patchZip = Path.Combine(tempDir, "darklu_patch.zip");
            DownloadFile(patchUrl, patchZip, 52f, 60f, "Uygulama indiriliyor (v" + remoteVer + ")...", ct, "DarkLu v" + remoteVer);

            if (!string.IsNullOrEmpty(expectedHash))
            {
                UpdateProgress(61f, "Dosyalar doğrulanıyor...", "Güvenlik kontrolü yapılıyor...");
                string actual = ComputeSha256(patchZip);
                if (!string.Equals(actual, expectedHash, StringComparison.OrdinalIgnoreCase))
                    throw new Exception("İndirilen dosya bozuk görünüyor. Lütfen tekrar deneyin.");
                AppendLog("Dosya bütünlüğü doğrulandı (SHA-256).");
            }

            UpdateProgress(63f, "Uygulama kuruluyor...", "Son düzenlemeler yapılıyor...");
            AppendLog("Uygulama dosyaları kopyalanıyor (ayar ve haritalar korunuyor)...");
            SafeExtractZip(patchZip, targetDir, ct);
            File.WriteAllText(Path.Combine(targetDir, "version.json"), manifestJson, new UTF8Encoding(false));

            ct.ThrowIfCancellationRequested();

            // 3. Verify or recreate .venv (detects moved/corrupted venv cleanly!)
            string embPy = Path.Combine(targetDir, ".python311", "python.exe");
            string venvDir = Path.Combine(targetDir, ".venv");
            string venvPy = Path.Combine(venvDir, "Scripts", "python.exe");
            string venvPyw = Path.Combine(venvDir, "Scripts", "pythonw.exe");

            bool venvHealthy = File.Exists(venvPy)
                            && File.Exists(venvPyw)
                            && IsVenvPointingToTarget(venvDir, targetDir)
                            && (RunHiddenExitCode(venvPy, "-m pip --version", targetDir, 12000) == 0);
            if (!venvHealthy)
            {
                if (Directory.Exists(venvDir))
                {
                    AppendLog("Bozuk veya taşınmış .venv tespit edildi, sıfırdan onarılıyor...");
                    UpdateProgress(65f, "Eski sanal ortam temizleniyor...", "Lütfen bekleyin...");
                    try { Directory.Delete(venvDir, true); } catch { }
                }
                UpdateProgress(66f, "Kurulum hazırlanıyor...", "Python sanal ortamı oluşturuluyor...");
                UpdateSubProgress(0f, "Python sanal ortamı (.venv) oluşturuluyor...", "...");
                AppendLog("Python sanal ortamı (.venv) oluşturuluyor...");
                RunHidden(embPy, "-m venv \"" + venvDir + "\"", targetDir, ct);
            }

            // 4. Granular component inspection (NEVER re-downloads 2.5 GB torch if already working!)
            UpdateProgress(68f, "Bileşenler kontrol ediliyor...", "Yüklü paketler taranıyor...");
            AppendLog("Yüklü paketler ve ekran kartı desteği tek tek kontrol ediliyor...");
            AppendLog(hasNvidia ? "Ekran kartı algılandı: NVIDIA GPU." : "NVIDIA ekran kartı algılanmadı: CPU modu kullanılacak.");

            bool hasCorePkgs = (RunHiddenExitCode(venvPy, "-c \"import numpy, cv2, PIL, mss, rapidocr\"", targetDir, 20000) == 0);
            bool hasOrtAny = (RunHiddenExitCode(venvPy, "-c \"import onnxruntime\"", targetDir, 15000) == 0);
            bool hasOrtGpu = hasNvidia && (RunHiddenExitCode(venvPy, "-c \"import importlib.metadata as m, onnxruntime as o; v=m.version('onnxruntime-gpu'); assert v.startswith('1.24.') and 'CUDAExecutionProvider' in o.get_available_providers()\"", targetDir, 15000) == 0);
            bool hasOrtCpuPkg = hasNvidia && (RunHiddenExitCode(venvPy, "-c \"import importlib.metadata as m; m.version('onnxruntime')\"", targetDir, 10000) == 0);
            bool hasTorchCuda = hasNvidia && (RunHiddenExitCode(venvPy, "-c \"import torch; assert torch.cuda.is_available()\"", targetDir, 30000) == 0);
            if (hasNvidia && hasOrtGpu && hasTorchCuda && !hasOrtCpuPkg)
            {
                // Verify CUDAExecutionProvider actually loads with torch's CUDA 12 DLLs (catches CUDA 12 vs 13 mismatch!)
                string sessCheck =
                    "import os,pathlib,importlib.util,onnxruntime as o; " +
                    "sp=importlib.util.find_spec('torch'); " +
                    "tl=(pathlib.Path(next(iter(sp.submodule_search_locations)))/'lib') if (sp and sp.submodule_search_locations) else None; " +
                    "((os.add_dll_directory(str(tl)),os.environ.__setitem__('PATH',str(tl)+os.pathsep+os.environ.get('PATH',''))) if (tl and tl.is_dir()) else None); " +
                    "s=o.InferenceSession(os.path.join(os.getcwd(),'models','genel.onnx'),providers=['CUDAExecutionProvider','CPUExecutionProvider']); " +
                    "assert 'CUDAExecutionProvider' in s.get_providers()";
                hasOrtGpu = (RunHiddenExitCode(venvPy, "-c \"" + sessCheck + "\"", targetDir, 30000) == 0);
            }

            AppendLog(string.Format(
                "Kontrol sonucu: Temel={0}, ONNX={1}, PyTorch-GPU={2}",
                hasCorePkgs ? "OK" : "Eksik",
                hasNvidia ? (hasOrtGpu && !hasOrtCpuPkg ? "GPU OK" : "Onarım Gerekli") : (hasOrtAny ? "CPU OK" : "Eksik"),
                hasNvidia ? (hasTorchCuda ? "OK" : "Eksik") : "Gerekmiyor"));

            WriteReqFiles(targetDir);

            if (hasNvidia)
            {
                // Step 4a: Remove conflicting CPU onnxruntime package if present so GPU provider isn't shadowed
                if (hasOrtCpuPkg)
                {
                    UpdateProgress(71f, "Paket çakışması gideriliyor...", "Eski CPU onnxruntime kaldırılıyor...");
                    AppendLog("Eski CPU onnxruntime paketi kaldırılıyor (GPU çakışma önlemi)...");
                    RunHidden(venvPy, "-m pip uninstall -y onnxruntime", targetDir, ct, true);
                    hasOrtGpu = false;
                }

                // Step 4b: Install core + onnxruntime-gpu ONLY if core or ORT-GPU is missing
                if (!hasCorePkgs || !hasOrtGpu)
                {
                    UpdateProgress(73f, "Temel ve GPU paketleri kuruluyor...", "Gerekli kütüphaneler indiriliyor...");
                    UpdateSubProgress(0f, "Temel paketler + onnxruntime-gpu kuruluyor...", "...");
                    AppendLog("Eksik temel/GPU paketleri kuruluyor (requirements-cuda.txt)...");
                    int rcCuda = RunHidden(venvPy, "-m pip install --no-cache-dir -r requirements-cuda.txt", targetDir, ct, true);
                    if (rcCuda != 0)
                    {
                        AppendLog("GPU paketleri kurulamadı, standart CPU paketlerine geçiliyor...");
                        UpdateProgress(78f, "Standart kurulum yapılıyor...", "Gerekli bileşenler yükleniyor...");
                        int rcCpuFb = RunHidden(venvPy, "-m pip install --no-cache-dir -r requirements-cpu.txt", targetDir, ct, true);
                        if (rcCpuFb != 0) throw new Exception("Kurulum tamamlanamadı. İnternet bağlantınızı kontrol edin.");
                    }
                    else
                    {
                        hasCorePkgs = true;
                        hasOrtGpu = true;
                    }
                }
                else
                {
                    AppendLog("Temel paketler ve onnxruntime-gpu zaten kurulu, atlandı.");
                }

                // Step 4c: Install PyTorch CUDA (~2.5 GB) ONLY if missing or broken!
                if (!hasTorchCuda && hasOrtGpu)
                {
                    UpdateProgress(82f, "Hızlandırma dosyaları yükleniyor...", "PyTorch CUDA hazırlanıyor...");
                    UpdateSubProgress(0f, "PyTorch CUDA paket adresi alınıyor...", "—");
                    bool torchOk = TryInstallTorchCudaWithProgress(venvPy, targetDir, tempDir, ct);
                    if (!torchOk)
                    {
                        AppendLog("Doğrudan indirme başarısız, pip üzerinden PyTorch CUDA deneniyor...");
                        UpdateSubProgress(0f, "pip üzerinden PyTorch CUDA kuruluyor...", "...");
                        int rcTorch = RunHidden(venvPy, "-m pip install --no-cache-dir torch==2.5.1+cu124 --index-url https://download.pytorch.org/whl/cu124", targetDir, ct, true);
                        torchOk = (rcTorch == 0);
                    }
                    if (!torchOk)
                    {
                        AppendLog("PyTorch CUDA kurulamadı; CPU yedeği kontrol ediliyor...");
                        UpdateProgress(88f, "Standart kurulum yapılıyor...", "CPU bileşenleri doğrulanıyor...");
                        int rcCpuFb = RunHidden(venvPy, "-m pip install --no-cache-dir -r requirements-cpu.txt", targetDir, ct, true);
                        if (rcCpuFb != 0) throw new Exception("Kurulum tamamlanamadı. İnternet bağlantınızı kontrol edin.");
                    }
                    else
                    {
                        UpdateSubProgress(100f, "PyTorch CUDA hazır", "%100", Theme.AccentGreen);
                        AppendLog("PyTorch CUDA kurulumu tamamlandı.");
                    }
                }
                else if (hasTorchCuda)
                {
                    UpdateProgress(90f, "GPU hızlandırma zaten kurulu", "PyTorch CUDA tekrar indirilmedi.");
                    UpdateSubProgress(100f, "PyTorch CUDA zaten mevcut", "%100", Theme.AccentGreen);
                    AppendLog("PyTorch CUDA zaten kurulu ve aktif — 2.5 GB indirme atlandı.");
                }
            }
            else
            {
                if (!hasCorePkgs || !hasOrtAny)
                {
                    UpdateProgress(74f, "Standart kurulum yapılıyor...", "Gerekli bileşenler yükleniyor...");
                    UpdateSubProgress(0f, "CPU paketleri kuruluyor...", "...");
                    AppendLog("CPU paketleri kuruluyor (requirements-cpu.txt)...");
                    int rcCpu = RunHidden(venvPy, "-m pip install --no-cache-dir -r requirements-cpu.txt", targetDir, ct, true);
                    if (rcCpu != 0) throw new Exception("Kurulum tamamlanamadı. İnternet bağlantınızı kontrol edin.");
                }
                else
                {
                    UpdateProgress(90f, "Dosyalar hazır", "Mevcut kurulum doğrulandı.");
                    AppendLog("Tüm temel paketler zaten kurulu.");
                }
            }

            ct.ThrowIfCancellationRequested();

            // 5. Pre-download RapidOCR models & run final end-to-end health check
            UpdateProgress(93f, "Bot kontrol okuma modelleri hazırlanıyor...", "İlk kullanım için doğrulanıyor...");
            UpdateSubProgress(50f, "RapidOCR modelleri doğrulanıyor...", "...");
            AppendLog("Bot kontrol yazı okuma modelleri (RapidOCR) doğrulanıyor...");
            int rcOcrWarm = RunHidden(venvPy, "-c \"from rapidocr import RapidOCR; RapidOCR(); print('OCR_OK')\"", targetDir, ct, true);
            AppendLog(rcOcrWarm == 0 ? "Bot kontrol okuma modelleri hazır." : "UYARI: RapidOCR model ön yüklemesi tamamlanamadı (ilk çalıştırmada tekrar denenecek).");

            string healthSummary = RunHealthCheck(venvPy, targetDir);
            AppendLog("Son sağlık kontrolü: " + healthSummary);
            if (hasNvidia && healthSummary.IndexOf("GPU", StringComparison.OrdinalIgnoreCase) < 0)
            {
                AppendLog("NOT: NVIDIA ekran kartı var ancak CUDA aktif olamadı; NVIDIA sürücünüzü güncellemeniz önerilir.");
            }

            ct.ThrowIfCancellationRequested();

            // 6. Desktop Shortcut
            if (makeShortcut)
            {
                UpdateProgress(97f, "Masaüstü kısayolu ekleniyor...", "Az kaldı...");
                AppendLog("Masaüstü kısayolu oluşturuluyor...");
                CreateDesktopShortcut(targetDir);
            }
            AppendLog("Kurulum başarıyla tamamlandı!");
        }

        private void CloseRunningTargetProcesses(string targetDir)
        {
            try
            {
                string normTarget = Path.GetFullPath(targetDir).TrimEnd('\\') + "\\";
                int closed = 0;
                foreach (string pname in new[] { "pythonw", "python" })
                {
                    foreach (var p in Process.GetProcessesByName(pname))
                    {
                        try
                        {
                            string exePath = p.MainModule != null ? p.MainModule.FileName : "";
                            if (!string.IsNullOrEmpty(exePath) &&
                                exePath.StartsWith(normTarget, StringComparison.OrdinalIgnoreCase))
                            {
                                p.Kill();
                                p.WaitForExit(3000);
                                closed++;
                            }
                        }
                        catch { }
                        finally { try { p.Dispose(); } catch { } }
                    }
                }
                if (closed > 0)
                {
                    AppendLog("Açık olan DarkLu uygulaması kapatıldı (" + closed + " işlem).");
                    Thread.Sleep(400);
                }
            }
            catch { }
        }

        private void CheckVcRedistWarning()
        {
            try
            {
                string dll = Path.Combine(Environment.SystemDirectory, "vcruntime140_1.dll");
                if (!File.Exists(dll))
                {
                    AppendLog("UYARI: Microsoft Visual C++ 2015-2022 (x64) eksik görünüyor (vcruntime140_1.dll). Hata alırsanız Microsoft VC++ x64 yükleyin.");
                }
            }
            catch { }
        }

        private void CheckDiskSpace(string targetDir, string tempDir, bool hasNvidia)
        {
            try
            {
                // Only require large free space if .venv or torch isn't already installed
                bool alreadyHasVenv = File.Exists(Path.Combine(targetDir, ".venv", "Scripts", "python.exe"));
                double needTargetGb = alreadyHasVenv ? 1.0 : (hasNvidia ? 5.5 : 1.2);
                double needTempGb = hasNvidia ? 3.0 : 0.3;

                string tRoot = Path.GetPathRoot(Path.GetFullPath(targetDir));
                string tmpRoot = Path.GetPathRoot(Path.GetFullPath(tempDir));
                if (!string.IsNullOrEmpty(tRoot))
                {
                    var di = new DriveInfo(tRoot);
                    double freeGb = di.AvailableFreeSpace / 1073741824.0;
                    if (freeGb < needTargetGb)
                        throw new Exception(string.Format("Kurulum sürücüsünde ({0}) yeterli boş alan yok ({1:0.1} GB boş, en az {2:0.1} GB gerekli).", tRoot, freeGb, needTargetGb));
                }
                if (!string.IsNullOrEmpty(tmpRoot) && !string.Equals(tRoot, tmpRoot, StringComparison.OrdinalIgnoreCase))
                {
                    var di = new DriveInfo(tmpRoot);
                    double freeGb = di.AvailableFreeSpace / 1073741824.0;
                    if (freeGb < needTempGb)
                        throw new Exception(string.Format("Geçici klasör sürücüsünde ({0}) yeterli boş alan yok ({1:0.1} GB boş, en az {2:0.1} GB gerekli).", tmpRoot, freeGb, needTempGb));
                }
            }
            catch (Exception ex)
            {
                if (ex.Message.IndexOf("yeterli boş alan yok", StringComparison.OrdinalIgnoreCase) >= 0)
                    throw;
            }
        }

        private static bool IsVenvPointingToTarget(string venvDir, string targetDir)
        {
            try
            {
                string cfg = Path.Combine(venvDir, "pyvenv.cfg");
                if (!File.Exists(cfg)) return false;
                string expectedHome = Path.GetFullPath(Path.Combine(targetDir, ".python311")).TrimEnd('\\');
                foreach (string line in File.ReadAllLines(cfg))
                {
                    if (line.TrimStart().StartsWith("home", StringComparison.OrdinalIgnoreCase))
                    {
                        int eq = line.IndexOf('=');
                        if (eq > 0)
                        {
                            string actualHome = Path.GetFullPath(line.Substring(eq + 1).Trim()).TrimEnd('\\');
                            return string.Equals(actualHome, expectedHome, StringComparison.OrdinalIgnoreCase);
                        }
                    }
                }
                return false;
            }
            catch { return false; }
        }

        private string RunHealthCheck(string venvPy, string targetDir)
        {
            try
            {
                string oneLine =
                    "import os,importlib.util,pathlib; sp=importlib.util.find_spec('torch'); " +
                    "tl=(pathlib.Path(next(iter(sp.submodule_search_locations)))/'lib') if (sp and sp.submodule_search_locations) else None; " +
                    "((os.add_dll_directory(str(tl)), os.environ.__setitem__('PATH', str(tl)+os.pathsep+os.environ.get('PATH',''))) if (tl and tl.is_dir()) else None); " +
                    "import numpy,cv2,PIL,mss,onnxruntime as o,rapidocr; " +
                    "g=('CUDAExecutionProvider' in o.get_available_providers()); " +
                    "t=__import__('torch') if g else None; " +
                    "g=bool(g and t and t.cuda.is_available()); " +
                    "print('Motor: ' + ('NVIDIA GPU (CUDA)' if g else 'CPU') + ' | Bot OCR: RapidOCR | Hazir')";
                var psi = new ProcessStartInfo
                {
                    FileName = venvPy,
                    Arguments = "-c \"" + oneLine + "\"",
                    WorkingDirectory = targetDir,
                    CreateNoWindow = true,
                    UseShellExecute = false,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    StandardOutputEncoding = Encoding.UTF8
                };
                using (var p = Process.Start(psi))
                {
                    string outTxt = p.StandardOutput.ReadToEnd().Trim();
                    if (!p.WaitForExit(25000)) { try { p.Kill(); } catch { } return "Kontrol zaman aşımına uğradı"; }
                    if (p.ExitCode == 0 && !string.IsNullOrEmpty(outTxt)) return outTxt;
                    return "Temel paket kontrolü uyarı verdi (kod: " + p.ExitCode + ")";
                }
            }
            catch (Exception ex) { return "Kontrol çalıştırılamadı: " + ex.Message; }
        }

        private static void WriteReqFiles(string targetDir)
        {
            string cpuReq = Path.Combine(targetDir, "requirements-cpu.txt");
            string cudaReq = Path.Combine(targetDir, "requirements-cuda.txt");
            string cpuBody = "numpy==1.26.4\r\nopencv-python==4.10.0.84\r\npillow==10.4.0\r\nmss==9.0.2\r\nonnxruntime>=1.20.1\r\nrapidocr>=3.10.1\r\n";
            string cudaBody = "numpy==1.26.4\r\nopencv-python==4.10.0.84\r\npillow==10.4.0\r\nmss==9.0.2\r\nonnxruntime-gpu==1.24.4\r\nrapidocr>=3.10.1\r\n";
            if (!File.Exists(cpuReq) || File.ReadAllText(cpuReq).IndexOf("rapidocr", StringComparison.OrdinalIgnoreCase) < 0)
                File.WriteAllText(cpuReq, cpuBody, new UTF8Encoding(false));
            if (!File.Exists(cudaReq) || File.ReadAllText(cudaReq).IndexOf("onnxruntime-gpu==1.24.4", StringComparison.OrdinalIgnoreCase) < 0 || File.ReadAllText(cudaReq).IndexOf("rapidocr", StringComparison.OrdinalIgnoreCase) < 0)
                File.WriteAllText(cudaReq, cudaBody, new UTF8Encoding(false));
        }

        private static bool CheckHasNvidia()
        {
            try
            {
                if (RunHiddenExitCode("nvidia-smi", "", Environment.SystemDirectory) == 0)
                    return true;
                string p = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "NVIDIA Corporation", "NVSMI", "nvidia-smi.exe");
                if (File.Exists(p) && RunHiddenExitCode(p, "", Environment.SystemDirectory) == 0)
                    return true;
            }
            catch { }
            return false;
        }

        private bool TryInstallTorchCudaWithProgress(string venvPy, string targetDir, string tempDir, CancellationToken ct)
        {
            try
            {
                string indexUrl = "https://download.pytorch.org/whl/cu124/torch/";
                string html = DownloadString(indexUrl);
                string foundHref = null;
                foreach (string rawLine in html.Split('\n'))
                {
                    if (rawLine.IndexOf("torch-2.5.1", StringComparison.OrdinalIgnoreCase) < 0) continue;
                    if (rawLine.IndexOf("cu124", StringComparison.OrdinalIgnoreCase) < 0) continue;
                    if (rawLine.IndexOf("cp311-cp311-win_amd64.whl", StringComparison.OrdinalIgnoreCase) < 0) continue;
                    int hIdx = rawLine.IndexOf("href=\"", StringComparison.OrdinalIgnoreCase);
                    if (hIdx < 0) continue;
                    int s = hIdx + 6;
                    int e = rawLine.IndexOf('"', s);
                    if (e <= s) continue;
                    foundHref = rawLine.Substring(s, e - s);
                    break;
                }
                if (string.IsNullOrEmpty(foundHref)) return false;

                string expectedSha = "";
                string dlUrl = foundHref;
                int hashPos = foundHref.IndexOf("#sha256=", StringComparison.OrdinalIgnoreCase);
                if (hashPos >= 0)
                {
                    expectedSha = foundHref.Substring(hashPos + 8).Trim().ToUpperInvariant();
                    dlUrl = foundHref.Substring(0, hashPos);
                }
                if (!dlUrl.StartsWith("http", StringComparison.OrdinalIgnoreCase))
                    dlUrl = new Uri(new Uri(indexUrl), dlUrl).ToString();

                string wheelPath = Path.Combine(tempDir, "torch-2.5.1+cu124-cp311-cp311-win_amd64.whl");
                AppendLog("PyTorch CUDA paketi indiriliyor (~2.5 GB). Canlı ilerleme aşağıda gösteriliyor...");
                DownloadFile(dlUrl, wheelPath, 82f, 90f, "Hızlandırma dosyaları indiriliyor...", ct, "PyTorch CUDA");

                if (!string.IsNullOrEmpty(expectedSha))
                {
                    UpdateProgress(90f, "PyTorch CUDA doğrulanıyor...", "Bütünlük kontrolü yapılıyor...");
                    UpdateSubProgress(100f, "PyTorch CUDA SHA-256 kontrolü...", "Doğrula");
                    string actualSha = ComputeSha256(wheelPath);
                    if (!string.Equals(actualSha, expectedSha, StringComparison.OrdinalIgnoreCase))
                    {
                        AppendLog("WARNING: PyTorch SHA-256 uyuşmadı, yeniden pip ile denenecek.");
                        return false;
                    }
                    AppendLog("PyTorch CUDA dosyası doğrulandı (SHA-256).");
                }

                UpdateProgress(91f, "PyTorch CUDA kuruluyor...", "Diskten kuruluyor, birkaç dakika sürebilir...");
                UpdateSubProgress(100f, "PyTorch CUDA paketi açılıyor ve kuruluyor...", "Kuruluyor");
                AppendLog("PyTorch CUDA yerel dosyadan kuruluyor...");
                int rc = RunHidden(venvPy, "-m pip install --no-cache-dir \"" + wheelPath + "\"", targetDir, ct, true);
                try { if (File.Exists(wheelPath)) File.Delete(wheelPath); } catch { }
                return rc == 0;
            }
            catch (OperationCanceledException) { throw; }
            catch (Exception ex)
            {
                AppendLog("WARNING: Doğrudan PyTorch indirme hatası: " + ex.Message);
                return false;
            }
        }

        private void DownloadFile(string url, string destPath, float pStart, float pEnd, string stage, CancellationToken ct, string subItemName = null)
        {
            string itemTitle = string.IsNullOrWhiteSpace(subItemName) ? "İndirme" : subItemName;
            const int maxAttempts = 3;
            for (int attempt = 1; attempt <= maxAttempts; attempt++)
            {
                try
                {
                    var req = (HttpWebRequest)WebRequest.Create(url);
                    req.UserAgent = "DarkLu-Setup/4";
                    req.AllowAutoRedirect = true;
                    req.Timeout = 30000;
                    req.ReadWriteTimeout = 60000;

                    using (var resp = (HttpWebResponse)req.GetResponse())
                    using (var stream = resp.GetResponseStream())
                    using (var outFs = File.Create(destPath))
                    {
                        long total = resp.ContentLength;
                        var buf = new byte[65536];
                        long readTotal = 0;
                        int n;
                        long lastUiTick = 0;
                        var sw = Stopwatch.StartNew();
                        while ((n = stream.Read(buf, 0, buf.Length)) > 0)
                        {
                            ct.ThrowIfCancellationRequested();
                            outFs.Write(buf, 0, n);
                            readTotal += n;
                            long nowTick = Environment.TickCount;
                            if (nowTick - lastUiTick >= 80 || (total > 0 && readTotal == total))
                            {
                                lastUiTick = nowTick;
                                double sec = Math.Max(0.1, sw.Elapsed.TotalSeconds);
                                double mbPerSec = (readTotal / 1048576.0) / sec;
                                string speedTxt = mbPerSec >= 0.1 ? string.Format(" • {0:0.0} MB/sn", mbPerSec) : "";
                                if (total > 0)
                                {
                                    float frac = Math.Min(1f, (float)readTotal / total);
                                    float p = pStart + frac * (pEnd - pStart);
                                    float subPct = frac * 100f;
                                    string sizeTxt = total >= 1073741824L
                                        ? string.Format("{0:0.00} / {1:0.00} GB", readTotal / 1073741824.0, total / 1073741824.0)
                                        : (total >= 1048576L
                                            ? string.Format("{0:0.0} / {1:0.0} MB", readTotal / 1048576.0, total / 1048576.0)
                                            : string.Format("{0:0} / {1:0} KB", readTotal / 1024.0, total / 1024.0));
                                    UpdateProgress(p, stage, sizeTxt + speedTxt);
                                    UpdateSubProgress(subPct, itemTitle + " indiriliyor: " + sizeTxt, "%" + ((int)Math.Round(subPct)).ToString(), Theme.AccentBlue);
                                }
                                else
                                {
                                    string dlTxt = string.Format("{0:0.0} MB indirildi{1}", readTotal / 1048576.0, speedTxt);
                                    UpdateProgress((pStart + pEnd) * 0.5f, stage, dlTxt);
                                    UpdateSubProgress(50f, itemTitle + " indiriliyor...", "...");
                                }
                            }
                        }
                    }
                    return;
                }
                catch (OperationCanceledException) { throw; }
                catch (Exception ex)
                {
                    if (attempt >= maxAttempts) throw;
                    AppendLog(string.Format("Bağlantı kesildi ({0}), tekrar deneniyor ({1}/{2})...", ex.Message, attempt + 1, maxAttempts));
                    Thread.Sleep(1500);
                }
            }
        }

        private static string DownloadString(string url)
        {
            var req = (HttpWebRequest)WebRequest.Create(url);
            req.UserAgent = "DarkLu-Setup/4";
            req.AllowAutoRedirect = true;
            req.Timeout = 15000;
            using (var resp = (HttpWebResponse)req.GetResponse())
            using (var sr = new StreamReader(resp.GetResponseStream(), Encoding.UTF8))
            {
                return sr.ReadToEnd();
            }
        }

        private static string ComputeSha256(string filePath)
        {
            using (var sha = SHA256.Create())
            using (var fs = File.OpenRead(filePath))
            {
                return BitConverter.ToString(sha.ComputeHash(fs)).Replace("-", "").ToUpperInvariant();
            }
        }

        private static void SafeExtractZip(string zipPath, string destDir, CancellationToken ct)
        {
            string fullDest = Path.GetFullPath(destDir).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
            using (var archive = ZipFile.OpenRead(zipPath))
            {
                foreach (var entry in archive.Entries)
                {
                    ct.ThrowIfCancellationRequested();
                    string entryPath = Path.GetFullPath(Path.Combine(destDir, entry.FullName));
                    if (!entryPath.StartsWith(fullDest, StringComparison.OrdinalIgnoreCase))
                        throw new Exception("Arşivde geçersiz dosya yolu: " + entry.FullName);

                    if (string.IsNullOrEmpty(entry.Name))
                    {
                        Directory.CreateDirectory(entryPath);
                        continue;
                    }
                    // Never overwrite existing user config or map data on reinstall
                    string rel = entry.FullName.Replace('/', '\\').TrimStart('\\');
                    if ((string.Equals(rel, "config.json", StringComparison.OrdinalIgnoreCase) ||
                         rel.StartsWith("maps\\", StringComparison.OrdinalIgnoreCase)) &&
                        File.Exists(entryPath))
                    {
                        continue;
                    }
                    Directory.CreateDirectory(Path.GetDirectoryName(entryPath));
                    for (int retry = 0; retry < 5; retry++)
                    {
                        try
                        {
                            entry.ExtractToFile(entryPath, true);
                            break;
                        }
                        catch (IOException)
                        {
                            if (retry == 4) throw;
                            Thread.Sleep(250);
                        }
                    }
                }
            }
        }

        private int RunHidden(string exe, string args, string cwd, CancellationToken ct, bool allowFail = false)
        {
            var psi = new ProcessStartInfo
            {
                FileName = exe,
                Arguments = args,
                WorkingDirectory = cwd,
                CreateNoWindow = true,
                UseShellExecute = false,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8,
                StandardErrorEncoding = Encoding.UTF8
            };
            psi.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
            psi.EnvironmentVariables["PIP_PROGRESS_BAR"] = "off";
            using (var proc = Process.Start(psi))
            {
                proc.OutputDataReceived += (s, ev) => { if (ev.Data != null) HandlePipLine(ev.Data); };
                proc.ErrorDataReceived += (s, ev) => { if (ev.Data != null) HandlePipLine(ev.Data); };
                proc.BeginOutputReadLine();
                proc.BeginErrorReadLine();

                var startedAt = DateTime.UtcNow;
                while (!proc.WaitForExit(200))
                {
                    if (ct.IsCancellationRequested)
                    {
                        try { proc.Kill(); } catch { }
                        ct.ThrowIfCancellationRequested();
                    }
                    if (!SilentMode && (DateTime.UtcNow - _lastLogUpdate).TotalSeconds >= 15.0)
                    {
                        int sec = (int)Math.Round((DateTime.UtcNow - startedAt).TotalSeconds);
                        AppendLog("İşlem devam ediyor, lütfen bekleyin... (" + sec + " sn)");
                    }
                }
                proc.WaitForExit();
                if (!allowFail && proc.ExitCode != 0)
                    throw new Exception("Kurulum adımı hata verdi (kod: " + proc.ExitCode + ").");
                return proc.ExitCode;
            }
        }

        private static int RunHiddenExitCode(string exe, string args, string cwd, int timeoutMs = 15000)
        {
            try
            {
                var psi = new ProcessStartInfo
                {
                    FileName = exe,
                    Arguments = args,
                    WorkingDirectory = cwd,
                    CreateNoWindow = true,
                    UseShellExecute = false
                };
                using (var proc = Process.Start(psi))
                {
                    if (!proc.WaitForExit(timeoutMs)) { try { proc.Kill(); } catch { } return -1; }
                    return proc.ExitCode;
                }
            }
            catch { return -1; }
        }

        private static void CreateDesktopShortcut(string targetDir)
        {
            string desktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
            string lnkPath = Path.Combine(desktop, "DarkLu.lnk");
            string pyw = Path.Combine(targetDir, ".venv", "Scripts", "pythonw.exe");
            string mainPy = Path.Combine(targetDir, "main.py");
            string ico = Path.Combine(targetDir, "templates", "app_icon.ico");

            Type shellType = Type.GetTypeFromProgID("WScript.Shell");
            dynamic shell = Activator.CreateInstance(shellType);
            dynamic sc = shell.CreateShortcut(lnkPath);
            sc.TargetPath = pyw;
            sc.Arguments = "\"" + mainPy + "\"";
            sc.WorkingDirectory = targetDir;
            if (File.Exists(ico)) sc.IconLocation = ico + ",0";
            sc.WindowStyle = 1;
            sc.Description = "Alfa2 Metin2 - DarkLu Bot";
            sc.Save();
        }

        private static void LaunchApp(string targetDir)
        {
            try
            {
                string pyw = Path.Combine(targetDir, ".venv", "Scripts", "pythonw.exe");
                string mainPy = Path.Combine(targetDir, "main.py");
                if (File.Exists(pyw) && File.Exists(mainPy))
                {
                    Process.Start(new ProcessStartInfo
                    {
                        FileName = pyw,
                        Arguments = "\"" + mainPy + "\"",
                        WorkingDirectory = targetDir,
                        UseShellExecute = false,
                        CreateNoWindow = true
                    });
                }
            }
            catch { }
        }

        [STAThread]
        private static int Main(string[] args)
        {
            try { SetProcessDPIAware(); } catch { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            if (args != null && args.Length > 0 && string.Equals(args[0], "--silent", StringComparison.OrdinalIgnoreCase))
            {
                string dir = args.Length > 1 && !string.IsNullOrWhiteSpace(args[1])
                    ? args[1]
                    : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "DarkLu");
                var form = new SetupForm { SilentMode = true, SilentDir = dir };
                Application.Run(form);
                return form.SilentSuccess ? 0 : 1;
            }
            Application.Run(new SetupForm());
            return 0;
        }
    }
}
