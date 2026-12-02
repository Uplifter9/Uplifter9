package com.majesticview.studio;
import android.Manifest;
import android.app.*;
import android.os.Bundle;
import android.content.*;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.graphics.Color;
import android.webkit.*;
import android.widget.*;
import android.view.*;

public class MainActivity extends Activity {
  WebView web; ValueCallback<Uri[]> chooser; Uri approved; PermissionRequest pending; EditText server;
  final int PICK=12, MIC=13, SAVE=14;
  volatile boolean localPage; byte[] pendingExport;
  static final int MAX_EXPORT_B64=140_000_000;
  /** Narrow bridge: only usable while the bundled file:///android_asset page is shown. Saves through SAF (user picks the location). */
  class LocalExport {
    /** Opens a provider website in the system browser: https + known provider hosts only. */
    @JavascriptInterface public void openSite(String url){
      if(!localPage||url==null)return; final Uri u=Uri.parse(url);
      String host=u.getHost()==null?"":u.getHost().toLowerCase(java.util.Locale.ROOT);
      boolean ok="https".equals(u.getScheme())&&java.util.Arrays.asList("suno.com","www.meta.ai","labs.google","klingai.com","grok.com","app.runwayml.com","hailuoai.video","www.midjourney.com","sora.com","elevenlabs.io","play.cartesia.ai","www.pexels.com").contains(host);
      if(!ok)return; runOnUiThread(()->{try{startActivity(new Intent(Intent.ACTION_VIEW,u));}catch(Exception e){Toast.makeText(MainActivity.this,"אין דפדפן זמין",Toast.LENGTH_LONG).show();}});
    }
    @JavascriptInterface public void save(String b64,String mime,String name){
      if(!localPage||b64==null||b64.isEmpty()||b64.length()>MAX_EXPORT_B64){runOnUiThread(()->Toast.makeText(MainActivity.this,"ייצוא נדחה",Toast.LENGTH_LONG).show());return;}
      final byte[] data; try{data=android.util.Base64.decode(b64,android.util.Base64.DEFAULT);}catch(IllegalArgumentException e){return;}
      final String type=(mime!=null&&mime.matches("video/(webm|mp4)(;.*)?"))?mime.split(";")[0]:"video/webm";
      final String title=(name!=null&&name.matches("[A-Za-z0-9._-]{1,64}"))?name:("majestic-view."+(type.endsWith("mp4")?"mp4":"webm"));
      runOnUiThread(()->{if(!localPage)return;pendingExport=data;Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT);i.addCategory(Intent.CATEGORY_OPENABLE);i.setType(type);i.putExtra(Intent.EXTRA_TITLE,title);try{startActivityForResult(i,SAVE);}catch(Exception e){pendingExport=null;Toast.makeText(MainActivity.this,"אין בורר קבצים זמין",Toast.LENGTH_LONG).show();}});
    }
  }
  boolean sameOrigin(Uri u){return approved!=null && "https".equalsIgnoreCase(u.getScheme()) && approved.getHost().equalsIgnoreCase(u.getHost()) && approved.getPort()==u.getPort();}
  @Override public void onCreate(Bundle b){super.onCreate(b);
    LinearLayout root=new LinearLayout(this);root.setOrientation(1);root.setBackgroundColor(Color.rgb(16,21,38));
    TextView title=new TextView(this);title.setText("MAJESTIC VIEW · STUDIO 11");title.setTextColor(Color.WHITE);title.setTextSize(19);title.setPadding(16,12,16,8);root.addView(title);
    server=new EditText(this);server.setSingleLine(true);server.setHint("https://כתובת-שרת-מאובטח");server.setText(getPreferences(0).getString("server",""));root.addView(server);
    LinearLayout buttons=new LinearLayout(this);Button connect=new Button(this);connect.setText("התחבר לאולפן");Button free=new Button(this);free.setText("רינדור מקומי");buttons.addView(connect,new LinearLayout.LayoutParams(0,-2,1));buttons.addView(free,new LinearLayout.LayoutParams(0,-2,1));root.addView(buttons);
    web=new WebView(this);root.addView(web,new LinearLayout.LayoutParams(-1,0,1));setContentView(root);web.getSettings().setJavaScriptEnabled(true);web.getSettings().setDomStorageEnabled(true);web.getSettings().setAllowFileAccess(false);web.getSettings().setAllowContentAccess(true);web.getSettings().setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);web.getSettings().setMediaPlaybackRequiresUserGesture(true);CookieManager.getInstance().setAcceptThirdPartyCookies(web,false);
    web.setWebViewClient(new WebViewClient(){@Override public void onPageStarted(WebView v,String url,android.graphics.Bitmap f){localPage=url!=null&&url.startsWith("file:///android_asset/");}@Override public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest r){Uri u=r.getUrl();if(sameOrigin(u))return false;if("https".equals(u.getScheme())){try{startActivity(new Intent(Intent.ACTION_VIEW,u));}catch(Exception e){} }return true;}});
    web.setWebChromeClient(new WebChromeClient(){@Override public boolean onShowFileChooser(WebView v,ValueCallback<Uri[]> cb,FileChooserParams p){if(chooser!=null)chooser.onReceiveValue(null);chooser=cb;try{startActivityForResult(p.createIntent(),PICK);return true;}catch(Exception e){chooser.onReceiveValue(null);chooser=null;return false;}}
      @Override public void onPermissionRequest(PermissionRequest request){runOnUiThread(()->{if(!sameOrigin(request.getOrigin())){request.deny();return;}boolean audio=false;for(String r:request.getResources())if(PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(r))audio=true;if(!audio){request.deny();return;}new AlertDialog.Builder(MainActivity.this).setMessage("לאפשר הקלטת מיקרופון באולפן המחובר?").setNegativeButton("לא",(d,w)->request.deny()).setPositiveButton("כן",(d,w)->{if(checkSelfPermission(Manifest.permission.RECORD_AUDIO)==PackageManager.PERMISSION_GRANTED)request.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});else{pending=request;requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO},MIC);}}).setOnCancelListener(d->request.deny()).show();});}});
    web.setDownloadListener((url,ua,disposition,mime,length)->{try{Uri u=Uri.parse(url);if(!sameOrigin(u)){Toast.makeText(this,"ייצוא מקומי: פתח בדפדפן תומך",Toast.LENGTH_LONG).show();return;} Intent intent=new Intent(Intent.ACTION_VIEW,u);startActivity(intent);}catch(Exception e){Toast.makeText(this,"פתח בדפדפן להורדה",Toast.LENGTH_LONG).show();}});
    connect.setOnClickListener(v->{Uri u=Uri.parse(server.getText().toString().trim());if(!"https".equalsIgnoreCase(u.getScheme())||u.getHost()==null||u.getUserInfo()!=null){Toast.makeText(this,"נדרשת כתובת HTTPS מאובטחת",Toast.LENGTH_LONG).show();return;}localPage=false;web.removeJavascriptInterface("MajesticExport");approved=u;getPreferences(0).edit().putString("server",u.toString()).apply();web.loadUrl(u.toString());});free.setOnClickListener(v->{approved=null;web.addJavascriptInterface(new LocalExport(),"MajesticExport");web.loadUrl("file:///android_asset/free.html");});free.performClick();
  }
  @Override protected void onActivityResult(int request,int result,Intent data){super.onActivityResult(request,result,data);if(request==PICK&&chooser!=null){chooser.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result,data));chooser=null;}
    if(request==SAVE){final byte[] bytes=pendingExport;pendingExport=null;if(result!=RESULT_OK||data==null||data.getData()==null||bytes==null)return;final Uri target=data.getData();
      new Thread(()->{boolean ok=false;try(java.io.OutputStream out=getContentResolver().openOutputStream(target)){if(out!=null){out.write(bytes);ok=true;}}catch(Exception e){}final boolean saved=ok;runOnUiThread(()->Toast.makeText(this,saved?"הסרטון נשמר":"השמירה נכשלה",Toast.LENGTH_LONG).show());}).start();}}
  @Override public void onRequestPermissionsResult(int r,String[] p,int[] g){super.onRequestPermissionsResult(r,p,g);if(r==MIC&&pending!=null){if(g.length>0&&g[0]==PackageManager.PERMISSION_GRANTED)pending.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});else pending.deny();pending=null;}}
}
