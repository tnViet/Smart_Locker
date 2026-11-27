import React,{useCallback,useState} from 'react';
import {AlertOctagon,CreditCard,DoorOpen,Info,LockKeyhole,RefreshCw,RotateCcw} from 'lucide-react';
import {api} from '../api/client';
import {usePolling} from '../hooks/usePolling';
import {useAuth} from '../context/AuthContext';
import {useToast} from '../context/ToastContext';
import {apiError,money} from '../utils/format';
import {AppNotice,Badge,Button,CompartmentCard,ErrorBox,Loading,Modal,PageHeader,SectionHeader} from '../components/UI';
export default function Compartments(){
 const [items,setItems]=useState(null),[error,setError]=useState(''),[modal,setModal]=useState(null),[reason,setReason]=useState(''),[busy,setBusy]=useState(false),[payModal,setPayModal]=useState(null),[payMethod,setPayMethod]=useState('');
 const {isAdmin}=useAuth(),toast=useToast();
 const reload=useCallback(async()=>{try{setItems(await api.compartments());setError('')}catch(e){setError(apiError(e))}},[]);
 usePolling(reload,3000);
 const act=async()=>{setBusy(true);try{
   if(modal.type==='open'){await api.adminOpen(modal.item.number,reason);toast('Đã xếp hàng lệnh mở. ESP32 nhận ở nhịp heartbeat tiếp theo.');}
   else{await api.adminReset(modal.item.number);toast(`Đã reset ngăn ${modal.item.number} về FREE`);}
   setModal(null);setReason('');await reload();
  }catch(e){toast(apiError(e),'error')}finally{setBusy(false)}};
 const payHost=(window.location.hostname==='localhost'||window.location.hostname==='127.0.0.1')?'192.168.1.235':window.location.hostname;
 const payUrl=payModal?.session?.pay_code?`http://${payHost}:9000/P/${payModal.session.pay_code}`:'';
 return <><PageHeader title="Quản lý ngăn tủ" eyebrow="LOCKER01 / COMPARTMENTS" description="Theo dõi cảm biến, trạng thái khóa và chọn phương thức thanh toán." actions={<Button icon={RefreshCw} variant="outline" onClick={reload}>Làm mới</Button>}/>
 <div className="info-strip"><Info size={18}/><span>Chỉ Backend được quyết định trạng thái ngăn. Dashboard hiển thị bốn trạng thái: FREE, OPEN, OCCUPIED, ERROR.</span></div>
 {error&&<ErrorBox message={error} onRetry={reload}/>}
 {!items?<Loading/>:<div className="comp-grid large">{items.map(item=><CompartmentCard key={item.number} item={item} action={isAdmin?<><Button icon={DoorOpen} variant="outline" disabled={item.status==='ERROR'} onClick={()=>{setReason('');setModal({type:'open',item})}}>Mở thủ công</Button><Button icon={RotateCcw} variant="soft" disabled={item.status!=='ERROR'} onClick={()=>setModal({type:'reset',item})}>Reset ngăn lỗi</Button></>:item.session?.pay_code?<Button icon={CreditCard} onClick={()=>{setPayMethod('');setPayModal(item)}}>📱 Quét QR / Chọn phương thức thanh toán</Button>:<span className="readonly-note"><LockKeyhole size={15}/> Ngăn đang trống · Quét thẻ RFID để gửi đồ</span>}/>)}</div>}
 <section className="panel help-panel"><SectionHeader title="Quy tắc thao tác" subtitle="Áp dụng theo thiết kế Backend của nhóm"/><div className="help-grid"><div><span>01</span><h3>Mở ngăn thủ công</h3><p>Lệnh được tạo ở Backend và chờ ESP32 nhận qua /heartbeat. Dashboard không trực tiếp cấp điện cho khóa.</p></div><div><span>02</span><h3>Ngăn lỗi</h3><p>Chỉ cho phép reset khi ngăn đang ERROR. Thao tác có thể kết thúc hoặc hủy phiên tương ứng.</p></div><div><span>03</span><h3>Thanh toán Người dùng</h3><p>Người dùng quét QR chọn Thanh toán tích hợp với vé gửi xe hoặc Thanh toán trực tiếp tại http://172.20.10.3:9000/P/&lt;MÃ_CODE&gt;.</p></div></div></section>
 {modal&&<Modal title={modal.type==='open'?`Mở thủ công ngăn ${modal.item.number}`:`Xác nhận reset ngăn ${modal.item.number}`} description={modal.type==='open'?'Lệnh được đặt hàng chờ, không có tác dụng mở tức thì.':'Ngăn ERROR sẽ trở về FREE; phiên đang gắn có thể bị kết thúc.'} onClose={()=>setModal(null)} footer={<><Button variant="outline" onClick={()=>setModal(null)}>Hủy</Button><Button disabled={busy||(modal.type==='open'&&reason.trim().length<3)} onClick={act}>{busy?'Đang gửi...':modal.type==='open'?'Tạo lệnh mở':'Xác nhận reset'}</Button></>}>
 {modal.type==='open'?<div className="form-field"><label htmlFor="open-reason">Lý do mở ngăn (bắt buộc)</label><textarea id="open-reason" rows="3" value={reason} onChange={e=>setReason(e.target.value)} placeholder="Ví dụ: Hỗ trợ khách hàng lấy đồ bị kẹt..."/><small>Thao tác chỉ dành cho admin. Không mở ngăn khi đang ERROR.</small></div>:<AppNotice>Reset ngăn lỗi là thao tác quản trị có thể ảnh hưởng tới phiên sử dụng. Hãy kiểm tra thực tế trước khi xác nhận.</AppNotice>}</Modal>}
 {payModal&&<Modal title={`Thanh toán Ngăn số ${payModal.number} (Phiên #${payModal.session?.id})`} description="Chọn phương thức thanh toán sau khi quét mã QR trên tủ thông minh." onClose={()=>setPayModal(null)} footer={<Button variant="outline" onClick={()=>setPayModal(null)}>Đóng</Button>}>
  <div style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:12}}>
    <button type="button" onClick={()=>setPayMethod('P2')} style={{padding:14,borderRadius:12,border:payMethod==='P2'?'2px solid #2563eb':'1px solid #cbd5e1',background:payMethod==='P2'?'#eff6ff':'#ffffff',cursor:'pointer',textAlign:'left'}}>
      <div style={{fontWeight:800,color:'#1d4ed8',fontSize:15}}>🚲 1. Thanh toán tích hợp</div>
      <div style={{fontSize:13,color:'#475569',marginTop:4}}>Tích hợp phí tủ ({money(payModal.session?.current_fee)}) vào vé gửi xe</div>
    </button>
    <button type="button" onClick={()=>setPayMethod('P1')} style={{padding:14,borderRadius:12,border:payMethod==='P1'?'2px solid #059669':'1px solid #cbd5e1',background:payMethod==='P1'?'#ecfdf5':'#ffffff',cursor:'pointer',textAlign:'left'}}>
      <div style={{fontWeight:800,color:'#047857',fontSize:15}}>💳 2. Thanh toán trực tiếp</div>
      <div style={{fontSize:13,color:'#475569',marginTop:4}}>Thanh toán trực tiếp phí gửi đồ ({money(payModal.session?.current_fee)})</div>
    </button>
  </div>
  {payMethod&&<div style={{marginTop:14,padding:16,borderRadius:12,background:payMethod==='P2'?'#dbeafe':'#d1fae5',border:payMethod==='P2'?'1.5px solid #2563eb':'1.5px solid #059669',textAlign:'center'}}>
    <div style={{fontSize:14,fontWeight:800,color:'#0f172a',marginBottom:6}}>
      {payMethod==='P2'?'🚲 Phương thức: Thanh toán tích hợp với Vé gửi xe':'💳 Phương thức: Thanh toán trực tiếp'}
    </div>
    <div style={{fontSize:13,color:'#334155',marginBottom:8}}>
      Đường dẫn cổng thanh toán:
    </div>
    <div style={{background:'#ffffff',padding:'10px 14px',borderRadius:10,border:'1px solid #94a3b8',fontWeight:800,fontSize:15,marginBottom:12,wordBreak:'break-all'}}>
      <a href={`/P/${payModal.session.pay_code}?mode=${payMethod}`} target="_blank" rel="noreferrer" style={{color:payMethod==='P2'?'#1d4ed8':'#047857',textDecoration:'underline'}}>
        {payUrl}
      </a>
    </div>
    <a className="btn btn-primary" href={`/P/${payModal.session.pay_code}?mode=${payMethod}`} target="_blank" rel="noreferrer" style={{display:'inline-flex',alignItems:'center',gap:6,textDecoration:'none'}}>
      🔗 Mở {payUrl} để thanh toán
    </a>
  </div>}
 </Modal>}
 </>;
}
