! Isolated uncoupled benchmark. Compile against the pinned FMI RoadSurf library.
program compare
 use iso_c_binding
 use RoadSurfVariables
 implicit none
 interface
  subroutine runsimulation(o,i,s,p,l) bind(c)
    use RoadSurfVariables
    type(OutputPointers)::o
    type(InputPointers)::i
    type(InputSettings)::s
    type(InputParameters)::p
    type(LocalParameters)::l
  end subroutine
 end interface
 integer,parameter::n=360
 integer::j
 type(InputSettings)::s
 type(InputParameters)::p
 type(LocalParameters)::l
 type(InputPointers)::ip
 type(OutputPointers)::op
 real(c_double),target::x(n,11),y(n,6),horizon(360)
 integer(c_int),target::date(n,6),phase(n)
 real(c_double)::dt
 dt=60d0
 s=InputSettings(n,0,0,0,dt,0d0,15,180,14400d0,1)
 l%tair_relax=-9999d0
 l%VZ_relax=-9999d0
 l%RH_relax=-9999d0
 l%couplingIndexI=-9999
 l%couplingTsurf=-9999d0
 l%lat=47d0
 l%lon=8d0
 l%sky_view=1d0
 l%InitLenI=0
 l%nCouplingObs=0
 l%couplingIndices=-9999
 l%couplingTsurfs=-9999d0
 include 'defaults.inc'
 p%MinPrecmm=.05d0*dt/3600
 p%MinWatmms=.01d0*dt/3600
 p%MinSnowmms=.1d0*dt/3600
 p%MaxWatmms=p%MaxPormms+p%MaxExtmms
 p%WDampLim=.1d0*p%MaxPormms
 p%WWetLim=.9d0*p%MaxPormms
 p%WWearLim=p%WDampLim
 p%MinDepmms=p%MinWatmms
 p%MinIcemms=p%MinPrecmm
 x=-9999d0
 y=-9999d0
 horizon=0d0
 do j=1,n
   read(*,*)x(j,1:7),phase(j)
   date(j,:)=[2026,1,1,(j-1)/60,mod(j-1,60),0]
 end do
 x(:,8)=0d0
 x(:,11)=0d0
 ip=InputPointers(n,c_loc(x(1,1)),c_loc(x(1,2)),c_loc(x(1,3)),c_loc(x(1,4)),c_loc(x(1,5)),c_loc(x(1,6)),c_loc(x(1,7)), &
     c_loc(x(1,8)),c_loc(x(1,9)),c_loc(x(1,10)),c_loc(phase),c_loc(horizon),c_loc(x(1,11)), &
     c_loc(date(1,1)),c_loc(date(1,2)),c_loc(date(1,3)),c_loc(date(1,4)),c_loc(date(1,5)),c_loc(date(1,6)))
 op=OutputPointers(n,c_loc(y(1,1)),c_loc(y(1,2)),c_loc(y(1,3)),c_loc(y(1,4)),c_loc(y(1,5)),c_loc(y(1,6)))
 call runsimulation(op,ip,s,p,l)
 do j=60,n,60
    write(*,'(6(es22.12,1x))') y(j,:)
 end do
end program
